"""Recorrências, parcelamentos e empréstimos: o modelo (Series) que gera os lançamentos.

  • recorrente sem fim: gera até 12 meses à frente e estende sozinha (refresh, uma vez por dia);
  • com nº de vezes ou parcelado/empréstimo: gera todas as ocorrências de uma vez;
  • cada ocorrência é um lançamento comum (pendente até ser pago); editar/excluir “esta e as próximas” ou “todas”
    é feito em ledger.update/ledger.delete, que usam as funções daqui para achar as ocorrências e ajustar o modelo.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid
from ..core.money import ZERO, D
from ..integrations.text import merchant_key
from ..models import FREQUENCIES, Account, Series, Transaction
from . import cards

log = logging.getLogger("financi.series")

HORIZON_MONTHS = 12
MAX_COUNT = 480
_refreshed: date | None = None


def horizon(today: date) -> date:
    return dates.month_end(dates.add_months(today, HORIZON_MONTHS))


def occurrence(s: Series, k: int) -> date:
    return dates.step(s.start_date, s.frequency, k, s.day)


def signed(tx_kind: str, amount) -> Decimal:
    v = abs(D(amount))
    return -v if tx_kind == "despesa" else v


def create(db: Session, *, kind: str, tx_kind: str, account: Account, description: str, amount, start_date: date,
           today: date, frequency: str = "mensal", end_date: date | None = None, count: int | None = None,
           category_id: int | None = None, notes: str | None = None, first_paid_at: date | None = None,
           amounts: list[Decimal] | None = None, start_k: int = 0, import_id: int | None = None) -> Series:
    if frequency not in FREQUENCIES:
        raise Invalid("Frequência inválida")
    if count is not None and not 1 <= count <= MAX_COUNT:
        raise Invalid(f"Número de vezes deve ser de 1 a {MAX_COUNT}")
    if end_date is not None and end_date < start_date:
        raise Invalid("A data final é anterior à primeira ocorrência")
    if D(amount) <= 0:
        raise Invalid("Informe um valor maior que zero")
    s = Series(kind=kind, tx_kind=tx_kind, account_id=account.id, category_id=category_id, description=description[:255],
               amount=abs(D(amount)), frequency=frequency, day=start_date.day if frequency != "semanal" else None,
               start_date=start_date, end_date=end_date, count=count, notes=notes, import_id=import_id)
    db.add(s)
    db.flush()
    generate(db, s, today, amounts=amounts, start_k=start_k, first_paid_at=first_paid_at)
    return s


def generate(db: Session, s: Series, today: date, *, amounts: list[Decimal] | None = None, start_k: int = 0,
             first_paid_at: date | None = None, invoices: cards.Invoices | None = None) -> list[Transaction]:
    """Cria as ocorrências que faltam (depois de generated_until) até o fim, o nº de vezes ou o horizonte."""
    account = db.get(Account, s.account_id)
    invoices = invoices or cards.Invoices(db)
    limit = horizon(today) if s.count is None else None
    new: list[Transaction] = []
    k = start_k
    while s.count is None or k < s.count:
        d = occurrence(s, k)
        if (s.end_date and d > s.end_date) or (limit and d > limit):
            break
        if s.generated_until is None or d > s.generated_until:
            value = amounts[k - start_k] if amounts else s.amount
            tx = Transaction(
                kind=s.tx_kind, account_id=account.id, date=d, amount=signed(s.tx_kind, value),
                description=s.description, merchant=merchant_key(s.description), category_id=s.category_id,
                categorized_by="manual" if s.category_id else None, reviewed=True, series_id=s.id,
                installment_n=k + 1 if s.kind != "recorrente" else None,
                installment_total=s.count if s.kind != "recorrente" else None,
                dedupe_key=f"gen-{s.id}-{k}", import_id=s.import_id,
                paid_at=first_paid_at if (first_paid_at and k == start_k) else None)
            if account.is_card:
                if s.kind != "recorrente":
                    tx.paid_at = d  # parcela no cartão: compromete o limite desde a compra
                cards.place(db, tx, account, invoices)
            db.add(tx)
            new.append(tx)
            s.generated_until = d
        k += 1
    db.flush()
    return new


def refresh(db: Session, today: date | None = None, force: bool = False) -> int:
    """Uma vez por dia: estende as recorrências sem fim e efetiva no cartão o que chegou na data."""
    global _refreshed
    today = today or dates.today()
    if _refreshed == today and not force:
        return 0
    lim = horizon(today)
    n = 0
    try:
        open_series = db.scalars(select(Series).where(Series.kind == "recorrente", Series.count.is_(None))).all()
        invoices = cards.Invoices(db)
        for s in open_series:
            if (s.generated_until is None or s.generated_until < lim) and (s.end_date is None or s.generated_until is None
                                                                            or s.end_date > s.generated_until):
                n += len(generate(db, s, today, invoices=invoices))
        card_ids = select(Account.id).where(Account.kind == "cartao").scalar_subquery()
        db.execute(update(Transaction).where(Transaction.account_id.in_(card_ids), Transaction.paid_at.is_(None),
                                             Transaction.kind != "transferencia", Transaction.date <= today)
                   .values(paid_at=Transaction.date).execution_options(synchronize_session=False))
        db.commit()
    except IntegrityError:  # outra instância gerou as mesmas ocorrências ao mesmo tempo
        db.rollback()
        log.info("refresh concorrente; ocorrências já geradas")
    _refreshed = today
    return n


def reset_refresh() -> None:
    global _refreshed
    _refreshed = None


def occurrences(db: Session, s: Series, from_date: date | None = None) -> list[Transaction]:
    q = select(Transaction).where(Transaction.series_id == s.id).order_by(Transaction.date, Transaction.id)
    if from_date is not None:
        q = q.where(Transaction.date >= from_date)
    return list(db.scalars(q))


def retemplate(s: Series, changes: dict, new_date: date | None, old_date: date | None) -> None:
    """Leva ao modelo o que mudou (vale para as próximas ocorrências geradas)."""
    for field in ("description", "category_id", "account_id", "notes"):
        if field in changes:
            setattr(s, field, changes[field])
    if "amount" in changes:
        s.amount = abs(D(changes["amount"]))
    if new_date and old_date and new_date != old_date:
        if s.frequency == "mensal" or s.frequency == "anual" and new_date.month == old_date.month:
            s.day = new_date.day
            if s.generated_until:
                s.generated_until = dates.day_in_month(s.generated_until, new_date.day)
        else:
            delta = new_date - old_date
            s.start_date += delta
            if s.generated_until:
                s.generated_until += delta


def shifted(t: Transaction, s: Series, new_date: date, old_date: date) -> date:
    """Nova data de uma ocorrência quando a data de uma delas muda em “esta e as próximas”/“todas”."""
    if s.frequency in ("mensal", "anual") and new_date.month == old_date.month and new_date.year == old_date.year:
        return dates.day_in_month(t.date, new_date.day)
    return t.date + (new_date - old_date)


def stop(db: Session, s: Series, from_date: date) -> int:
    """Encerra a série: apaga as ocorrências a partir de `from_date` e não gera mais."""
    gone = occurrences(db, s, from_date)
    for t in gone:
        db.delete(t)
    s.end_date = from_date - timedelta(days=1)
    db.flush()
    if not db.scalar(select(func.count()).select_from(Transaction).where(Transaction.series_id == s.id)):
        db.delete(s)
        db.flush()
    return len(gone)


def summaries(db: Session, items: list[Series], today: date) -> list[dict]:
    """Situação de cada série: quantas pagas/pendentes, próxima ocorrência e quanto falta."""
    if not items:
        return []
    ids = [s.id for s in items]
    rows = db.execute(select(
        Transaction.series_id,
        func.count(Transaction.paid_at),
        func.count() - func.count(Transaction.paid_at),
        func.min(Transaction.date).filter(Transaction.paid_at.is_(None)),
        func.max(Transaction.date),
        func.coalesce(func.sum(Transaction.amount).filter(Transaction.paid_at.is_(None)), 0),
        func.coalesce(func.sum(Transaction.amount).filter(Transaction.date > today), 0),
        func.count().filter(Transaction.date > today),
        func.min(Transaction.date).filter(Transaction.date > today),
    ).where(Transaction.series_id.in_(ids)).group_by(Transaction.series_id)).all()
    stats = {r[0]: r[1:] for r in rows}
    out = []
    for s in items:
        paid, pending, next_pending, last, pending_sum, future_sum, future_n, next_future = \
            stats.get(s.id, (0, 0, None, None, 0, 0, 0, None))
        open_ended = s.count is None and s.end_date is None
        account = s.account
        # no cartão as parcelas já estão efetivadas (comprometem o limite): o que "falta" é o que ainda vai cair
        if account.is_card:
            remaining_n, remaining_sum, nxt = future_n, abs(D(future_sum)), next_future
        else:
            remaining_n, remaining_sum, nxt = pending, abs(D(pending_sum)), next_pending
        out.append({
            "id": s.id, "kind": s.kind, "tx_kind": s.tx_kind, "description": s.description, "amount": D(s.amount),
            "frequency": s.frequency, "day": s.day, "start_date": s.start_date, "end_date": s.end_date, "count": s.count,
            "account_id": s.account_id, "category_id": s.category_id, "notes": s.notes,
            "paid": paid, "remaining": None if open_ended else remaining_n,
            "remaining_amount": None if open_ended else remaining_sum, "next_date": nxt, "last_date": last,
            "active": open_ended or bool(remaining_n) or (last is not None and last >= today),
        })
    return out


def total_amount(items: list[Transaction]) -> Decimal:
    return sum((abs(D(t.amount)) for t in items), ZERO)
