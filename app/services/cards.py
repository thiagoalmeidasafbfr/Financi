"""Cartões de crédito: faturas (em qual cai cada compra), situação, limite e pagamento.

Regras:
  • a compra feita até o dia do fechamento cai na fatura que fecha naquele mês; depois dele, na do mês seguinte;
  • a fatura vence no mesmo mês do fechamento se o dia do vencimento for maior que o do fechamento, senão no seguinte;
  • total da fatura = compras − estornos/créditos (pendentes inclusive: assinatura que ainda vai cair);
  • pagamento = transferência da conta para o cartão ligada à fatura; restante = total − pago;
  • limite usado = tudo o que foi comprado e ainda não foi pago (parcelas futuras inclusive).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid, NotFound
from ..core.money import ZERO, D
from ..models import LIQUID_KINDS, Account, Invoice, Transaction


def invoice_month(d: date, closing_day: int) -> date:
    m = dates.month_start(d)
    return m if d <= dates.day_in_month(m, closing_day) else dates.add_months(m, 1)


def invoice_dates(month: date, closing_day: int, due_day: int) -> tuple[date, date]:
    closing = dates.day_in_month(month, closing_day)
    due = dates.day_in_month(month if due_day > closing_day else dates.add_months(month, 1), due_day)
    return closing, due


class Invoices:
    """Acha ou cria faturas, com cache (uma importação toca muitas vezes as mesmas)."""

    def __init__(self, db: Session):
        self.db = db
        self.cache: dict[tuple[int, date], Invoice] = {}

    def for_month(self, card: Account, month: date) -> Invoice:
        key = (card.id, month)
        inv = self.cache.get(key)
        if inv is None:
            inv = self.db.scalar(select(Invoice).where(Invoice.account_id == card.id, Invoice.month == month))
            if inv is None:
                closing, due = invoice_dates(month, card.closing_day or 1, card.due_day or 10)
                inv = Invoice(account_id=card.id, month=month, closing_date=closing, due_date=due)
                self.db.add(inv)
                self.db.flush()
            self.cache[key] = inv
        return inv

    def for_date(self, card: Account, d: date) -> Invoice:
        return self.for_month(card, invoice_month(d, card.closing_day or 1))

    def to_pay(self, card: Account, on: date, fallback: bool = True) -> Invoice | None:
        """Fatura que um pagamento feito em `on` quita: a mais antiga das que já fecharam e ainda têm saldo; senão a
        última que fechou. Sem nenhuma fechada: a aberta (fallback) ou nenhuma — no extrato importado, é o pagamento
        de uma fatura anterior ao histórico do app, que fica sem fatura (não abate as que estão no app)."""
        closed = list(self.db.scalars(select(Invoice).where(Invoice.account_id == card.id, Invoice.closing_date < on)
                                      .order_by(Invoice.closing_date.desc()).limit(6)))
        if closed:
            totals = totals_by_invoice(self.db, [i.id for i in closed])
            owed = [inv for inv in closed if totals.get(inv.id, Totals()).remaining > 0]
            return owed[-1] if owed else closed[0]
        return self.for_date(card, on) if fallback else None


def place(db: Session, tx: Transaction, card: Account, invoices: Invoices | None = None) -> None:
    """Põe a compra na fatura certa. No cartão a compra vale na data (efetivada); recorrência futura fica pendente."""
    if tx.kind == "transferencia":
        return
    tx.invoice_id = (invoices or Invoices(db)).for_date(card, tx.date).id
    tx.due_date = None
    if tx.paid_at is not None or tx.date <= dates.today():
        tx.paid_at = tx.date


@dataclass
class Totals:
    charges: Decimal = ZERO  # compras − estornos (positivo = a pagar), pendentes inclusive
    paid: Decimal = ZERO
    scheduled: Decimal = ZERO  # pagamentos agendados (pendentes)
    posted: Decimal = ZERO  # só o que já foi cobrado (ocupa o limite)

    @property
    def remaining(self) -> Decimal:
        return self.charges - self.paid


def totals_by_invoice(db: Session, invoice_ids: list[int]) -> dict[int, Totals]:
    if not invoice_ids:
        return {}
    is_payment = Transaction.kind == "transferencia"
    rows = db.execute(select(
        Transaction.invoice_id,
        func.coalesce(func.sum(case((~is_payment, Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((is_payment & Transaction.paid_at.is_not(None), Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((is_payment & Transaction.paid_at.is_(None), Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((~is_payment & Transaction.paid_at.is_not(None), Transaction.amount), else_=0)), 0),
    ).where(Transaction.invoice_id.in_(invoice_ids)).group_by(Transaction.invoice_id)).all()
    return {iid: Totals(-D(c), D(p), D(s), -D(posted)) for iid, c, p, s, posted in rows}


def status(inv: Invoice, t: Totals, today: date) -> str:
    if t.charges > 0 and t.remaining <= 0:
        return "paga"
    if today <= inv.closing_date:
        return "aberta"
    if t.remaining <= 0:
        return "paga"
    return "vencida" if today > inv.due_date else "fechada"


def invoice_out(inv: Invoice, t: Totals, today: date) -> dict:
    return {"id": inv.id, "account_id": inv.account_id, "month": inv.month, "closing_date": inv.closing_date,
            "due_date": inv.due_date, "total": t.charges, "paid": t.paid, "scheduled": t.scheduled,
            "remaining": max(t.remaining, ZERO), "credit": max(-t.remaining, ZERO), "status": status(inv, t, today)}


def committed(db: Session, card_ids: list[int]) -> dict[int, Decimal]:
    """Limite usado por cartão: o que já foi cobrado (parcelas futuras inclusive) e ainda não foi pago, fatura a fatura,
    mais a dívida anterior informada no saldo inicial."""
    if not card_ids:
        return {}
    invs = db.execute(select(Invoice.id, Invoice.account_id).where(Invoice.account_id.in_(card_ids))).all()
    tot = totals_by_invoice(db, [i for i, _ in invs])
    used = {cid: ZERO for cid in card_ids}
    for iid, cid in invs:
        t = tot.get(iid)
        if t is not None:
            used[cid] += max(t.posted - t.paid, ZERO)
    for a in db.scalars(select(Account).where(Account.id.in_(card_ids))):
        used[a.id] += max(-D(a.opening_balance), ZERO)
    return used


def overview(db: Session, cards: list[Account], today: date) -> list[dict]:
    """Resumo de cada cartão: fatura atual, faturas fechadas a pagar, próximas e limite."""
    if not cards:
        return []
    ids = [c.id for c in cards]
    invs = list(db.scalars(select(Invoice).where(Invoice.account_id.in_(ids)).order_by(Invoice.month)))
    tot = totals_by_invoice(db, [i.id for i in invs])
    used = committed(db, ids)
    out = []
    for card in cards:
        mine = [invoice_out(i, tot.get(i.id, Totals()), today) for i in invs if i.account_id == card.id]
        current_month = invoice_month(today, card.closing_day or 1)
        current = next((i for i in mine if i["month"] == current_month), None)
        to_pay = [i for i in mine if i["status"] in ("fechada", "vencida")]
        upcoming = [i for i in mine if i["month"] > current_month and i["total"] > 0][:12]
        limit = D(card.credit_limit) if card.credit_limit is not None else None
        closing, due = invoice_dates(current_month, card.closing_day or 1, card.due_day or 10)
        out.append({
            "account_id": card.id, "name": card.name, "institution": card.institution, "owner_id": card.owner_id,
            "closing_day": card.closing_day, "due_day": card.due_day, "payment_account_id": card.payment_account_id,
            "limit": limit, "limit_used": used.get(card.id, ZERO),
            "limit_available": (limit - used.get(card.id, ZERO)) if limit is not None else None,
            "current": current or {"id": None, "month": current_month, "closing_date": closing, "due_date": due,
                                   "total": ZERO, "paid": ZERO, "scheduled": ZERO, "remaining": ZERO, "credit": ZERO,
                                   "status": "aberta"},
            "to_pay": to_pay,
            "upcoming": upcoming,
        })
    return out


def invoices(db: Session, card: Account, today: date) -> list[dict]:
    invs = list(db.scalars(select(Invoice).where(Invoice.account_id == card.id).order_by(Invoice.month.desc())))
    tot = totals_by_invoice(db, [i.id for i in invs])
    return [invoice_out(i, tot.get(i.id, Totals()), today) for i in invs]


def get_invoice(db: Session, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Fatura não encontrada")
    return inv


def invoice_summary(db: Session, inv: Invoice, today: date) -> dict:
    return invoice_out(inv, totals_by_invoice(db, [inv.id]).get(inv.id, Totals()), today)


def due_by(db: Session, card_ids: list[int], until: date, today: date) -> list[dict]:
    """Faturas com saldo a pagar e vencimento até `until` (as vencidas inclusive), para saldo disponível e projeção."""
    if not card_ids:
        return []
    invs = list(db.scalars(select(Invoice).where(Invoice.account_id.in_(card_ids), Invoice.due_date <= until)))
    tot = totals_by_invoice(db, [i.id for i in invs])
    out = []
    for inv in invs:
        t = tot.get(inv.id, Totals())
        if t.remaining > 0:
            out.append({"invoice_id": inv.id, "account_id": inv.account_id, "due_date": inv.due_date,
                        "month": inv.month, "remaining": t.remaining, "status": status(inv, t, today)})
    return out


def pay(db: Session, inv: Invoice, from_account_id: int, amount, on: date | None, paid: bool, today: date) -> str:
    """Paga (ou agenda) a fatura com uma transferência da conta para o cartão. Devolve o id da transferência."""
    card = db.get(Account, inv.account_id)
    src = db.get(Account, from_account_id)
    if src is None or not src.active or src.kind not in LIQUID_KINDS:
        raise Invalid("Escolha uma conta corrente, poupança ou carteira para pagar a fatura")
    value = D(amount) if amount is not None else invoice_summary(db, inv, today)["remaining"]
    if value <= 0:
        raise Invalid("Esta fatura não tem saldo a pagar")
    on = on or (today if paid else max(inv.due_date, today))
    if paid and on > today:
        raise Invalid("Pagamento com data futura fica agendado: desmarque “pago”")
    tid = str(uuid.uuid4())
    label = f"Fatura {card.name} {inv.month:%m/%Y}"
    for acc, signed in ((src, -value), (card, value)):
        db.add(Transaction(kind="transferencia", account_id=acc.id, date=on, paid_at=on if paid else None, amount=signed,
                           description=label, merchant="PAGAMENTO FATURA", transfer_id=tid, reviewed=True,
                           invoice_id=inv.id if acc is card else None, dedupe_key=f"man-{uuid.uuid4().hex}"))
    db.flush()
    return tid


def reconfigure(db: Session, card: Account, today: date) -> None:
    """Mudou o dia de fechamento/vencimento: refaz as faturas que ainda não fecharam e recoloca as compras delas."""
    open_invs = list(db.scalars(select(Invoice).where(Invoice.account_id == card.id, Invoice.closing_date >= today)))
    if not open_invs:
        return
    for inv in open_invs:
        inv.closing_date, inv.due_date = invoice_dates(inv.month, card.closing_day or 1, card.due_day or 10)
    db.flush()
    helper = Invoices(db)
    txs = list(db.scalars(select(Transaction).where(Transaction.invoice_id.in_([i.id for i in open_invs]),
                                                    Transaction.kind != "transferencia")))
    for tx in txs:
        target = helper.for_date(card, tx.date)
        if target.closing_date >= today or target.id == tx.invoice_id:
            tx.invoice_id = target.id
    db.flush()
    for inv in open_invs:
        if not db.scalar(select(func.count()).select_from(Transaction).where(Transaction.invoice_id == inv.id)):
            db.delete(inv)
    db.flush()
