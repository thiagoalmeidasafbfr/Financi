"""Empréstimos, consignados, financiamentos e acordos: as parcelas (série do tipo empréstimo), o saldo devedor e a quitação.

Saldo devedor = valor presente das parcelas que faltam pela taxa do contrato (parcela / (1 + i)^(dias/30));
sem taxa, a soma das parcelas. A quitação antecipada substitui as parcelas pendentes por um único lançamento."""
from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..core import dates
from ..core.errors import Invalid, NotFound
from ..core.money import ZERO, D
from ..integrations.text import merchant_key
from ..integrations.text import normalize_description as norm
from ..models import LIQUID_KINDS, LOAN_KINDS, Account, Category, Loan, Transaction
from . import ledger, scope, series

CATEGORY_BY_KIND = {"consignado": "Consignado", "financiamento": "Financiamento"}


def open_term_installments(installment: Decimal, rate: float | None, balance: Decimal) -> int:
    """Quantas parcelas faltam numa dívida sem prazo pagando `installment` por mês (0 = a parcela não cobre os juros)."""
    inst, bal = float(installment), float(balance)
    if inst <= 0 or bal <= 0:
        return 0
    if not rate:
        return math.ceil(bal / inst - 1e-9)
    if inst <= bal * rate:
        return 0
    return math.ceil(-math.log(1 - rate * bal / inst) / math.log(1 + rate) - 1e-9)


def present_value(items: list[Transaction], rate: float | None, on: date) -> Decimal:
    """Valor em `on` das parcelas: as já vencidas pelo valor cheio, as futuras descontadas pelos dias até o vencimento."""
    total = 0.0
    for t in items:
        v = float(abs(t.amount))
        due = t.due_date or t.date
        days = (due - on).days
        total += v / (1 + rate) ** (days / 30) if rate and days > 0 else v
    return D(total)


def get(db: Session, loan_id: int) -> Loan:
    loan = db.get(Loan, loan_id)
    if loan is None:
        raise NotFound("Empréstimo não encontrado")
    return loan


def _category_for(db: Session, kind: str) -> int | None:
    want = norm(CATEGORY_BY_KIND.get(kind, "Parcela de empréstimo"))
    for c in db.scalars(select(Category).where(Category.kind == "despesa", Category.active.is_(True))):
        if norm(c.name) == want:
            return c.id
    return None


def _rate(value) -> float | None:
    """Juros ao mês em %: 1,89 → 0.0189."""
    if value in (None, ""):
        return None
    r = float(value)
    if r < 0 or r > 30:
        raise Invalid("Juros ao mês: informe em %, de 0 a 30")
    return r / 100 if r else None


def create(db: Session, data: dict, today: date) -> Loan:
    name = (data.get("name") or "").strip()
    if not name:
        raise Invalid("Informe o nome do empréstimo")
    kind = data.get("loan_kind") or "emprestimo"
    if kind not in LOAN_KINDS:
        raise Invalid("Tipo de empréstimo inválido")
    installment = D(data.get("installment"))
    if installment <= 0:
        raise Invalid("Informe o valor da parcela")
    rate = _rate(data.get("monthly_rate"))
    acc = ledger._account(db, data.get("account_id"), "a conta de onde saem as parcelas")
    if acc.kind not in LIQUID_KINDS:
        raise Invalid("As parcelas saem de uma conta corrente, poupança ou carteira")
    total, first = data.get("total"), data.get("first_due")
    informed = D(data["balance"]) if data.get("balance") not in (None, "") else None
    if total:
        if not first:
            raise Invalid("Informe a data da 1ª parcela")
        if not 1 <= total <= series.MAX_COUNT:
            raise Invalid("Número de parcelas inválido")
        paid = data.get("paid_count")
        if paid is None:  # as que já venceram são dadas como pagas
            paid = sum(1 for k in range(total) if dates.shift_months(first, k) < today)
        if not 0 <= paid <= total:
            raise Invalid("Parcelas pagas: de 0 ao total")
        start_k = paid
    else:  # sem prazo (acordo, rotativo): estima as parcelas pelo saldo devedor
        if informed is None or informed <= 0:
            raise Invalid("Informe o nº de parcelas ou o saldo devedor")
        total = open_term_installments(installment, rate, informed)
        if not total:
            raise Invalid("A parcela não cobre nem os juros: a dívida não acaba. Confira os valores")
        first = first or dates.shift_months(today, 1)
        start_k = 0
    cat = ledger._category(db, data.get("category_id"), "despesa") if data.get("category_id") else None
    s = series.create(db, kind="emprestimo", tx_kind="despesa", account=acc, description=name, amount=installment,
                      start_date=first, today=today, count=total, category_id=cat.id if cat else _category_for(db, kind),
                      notes=None, start_k=start_k)
    loan = Loan(series_id=s.id, loan_kind=kind, creditor=(data.get("creditor") or "").strip() or None, monthly_rate=rate,
                informed_balance=informed, notes=(data.get("notes") or "").strip() or None)
    db.add(loan)
    db.flush()
    return loan


def update(db: Session, loan: Loan, data: dict, today: date) -> Loan:
    s = loan.series
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise Invalid("Informe o nome do empréstimo")
        data["description"] = name
    if "loan_kind" in data:
        if data["loan_kind"] not in LOAN_KINDS:
            raise Invalid("Tipo de empréstimo inválido")
        loan.loan_kind = data["loan_kind"]
    if "creditor" in data:
        loan.creditor = (data["creditor"] or "").strip() or None
    if "monthly_rate" in data:
        loan.monthly_rate = _rate(data["monthly_rate"])
    if "notes" in data:
        loan.notes = (data["notes"] or "").strip() or None
    changes = {k: data[k] for k in ("description", "category_id", "account_id") if k in data}
    if "installment" in data:
        changes["amount"] = data["installment"]
    if changes:
        first = next((t for t in series.occurrences(db, s) if t.paid_at is None), None)
        if first is not None:
            ledger.update(db, first.id, changes, today, "next")
        else:
            series.retemplate(s, changes, None, None)
    db.flush()
    return loan


def _status(loan: Loan, items: list[Transaction], today: date) -> dict:
    s = loan.series
    installments = [t for t in items if t.installment_n is not None]
    pending = [t for t in installments if t.paid_at is None]
    payoff = next((t for t in items if t.installment_n is None), None)
    before = min((t.installment_n for t in installments), default=1) - 1  # pagas antes do cadastro
    paid = before + sum(1 for t in installments if t.paid_at is not None)
    pending_all = [t for t in items if t.paid_at is None]
    balance = present_value(pending_all, loan.monthly_rate, today)
    total_left = sum((abs(D(t.amount)) for t in pending_all), ZERO)
    overdue = [t for t in pending_all if (t.due_date or t.date) < today]
    nxt = min((t.due_date or t.date for t in pending_all), default=None)
    end = max((t.date for t in items), default=None)
    return {
        "id": loan.id, "series_id": s.id, "name": s.description, "loan_kind": loan.loan_kind, "creditor": loan.creditor,
        "installment": D(s.amount), "monthly_rate": round(loan.monthly_rate * 100, 4) if loan.monthly_rate else None,
        "total": s.count, "paid": max(paid, 0), "remaining": len(pending), "overdue": len(overdue),
        "balance": balance, "total_left": total_left, "interest_left": max(total_left - balance, ZERO),
        "next_due": nxt, "end_date": end, "account_id": s.account_id, "category_id": s.category_id,
        "informed_balance": D(loan.informed_balance) if loan.informed_balance is not None else None, "notes": loan.notes,
        "payoff": {"date": payoff.date, "amount": abs(D(payoff.amount)), "paid": payoff.paid_at is not None} if payoff else None,
        "active": bool(pending_all),
    }


def overview(db: Session, person, today: date) -> dict:
    loans = list(db.scalars(select(Loan).options(selectinload(Loan.series))))
    ids = scope.account_ids(db, person)
    if ids is not None:
        loans = [ln for ln in loans if ln.series.account_id in ids]
    by_series: dict[int, list[Transaction]] = {ln.series_id: [] for ln in loans}
    if by_series:
        for t in db.scalars(select(Transaction).where(Transaction.series_id.in_(by_series)).order_by(Transaction.date)):
            by_series[t.series_id].append(t)
    items = [_status(ln, by_series[ln.series_id], today) for ln in loans]
    items.sort(key=lambda x: (not x["active"], -(x["monthly_rate"] or 0), x["name"]))
    active = [x for x in items if x["active"]]
    month_end = dates.month_end(today)
    return {
        "loans": items,
        "balance": sum((x["balance"] for x in active), ZERO),
        "monthly": sum((x["installment"] for x in active if x["remaining"]), ZERO),
        "due_this_month": sum((abs(D(t.amount)) for ts in by_series.values() for t in ts
                               if t.paid_at is None and (t.due_date or t.date) <= month_end), ZERO),
        # quitar primeiro o de juros mais altos (avalanche) economiza mais; o de menor saldo (bola de neve) alivia antes
        "avalanche": [x["id"] for x in active if x["monthly_rate"]],
        "snowball": [x["id"] for x in sorted(active, key=lambda x: x["balance"])],
    }


def payoff_preview(db: Session, loan: Loan, on: date, today: date) -> dict:
    pending = [t for t in series.occurrences(db, loan.series) if t.paid_at is None]
    if not pending:
        raise Invalid("Não há parcelas a pagar")
    value = present_value(pending, loan.monthly_rate, on)
    total = sum((abs(D(t.amount)) for t in pending), ZERO)
    return {"date": on, "value": value, "installments": len(pending), "total_left": total, "savings": max(total - value, ZERO),
            "has_rate": bool(loan.monthly_rate)}


def register_payoff(db: Session, loan: Loan, on: date, today: date, amount=None, account_id: int | None = None,
                    paid: bool = False) -> Transaction:
    """Quitação: as parcelas pendentes saem e entra um lançamento com o valor da quitação (pago ou agendado)."""
    s = loan.series
    preview = payoff_preview(db, loan, on, today)
    value = D(amount) if amount not in (None, "") else preview["value"]
    if value <= 0:
        raise Invalid("Informe o valor da quitação")
    if paid and on > today:
        raise Invalid("Quitação com data futura fica agendada: desmarque “pago”")
    acc = ledger._account(db, account_id or s.account_id)
    for t in series.occurrences(db, s):
        if t.paid_at is None:
            db.delete(t)
    desc = f"Quitação {s.description}"
    tx = Transaction(kind="despesa", account_id=acc.id, date=on, paid_at=on if paid else None, amount=-value,
                     description=desc[:255], merchant=merchant_key(desc), category_id=s.category_id,
                     categorized_by="manual" if s.category_id else None, reviewed=True, series_id=s.id,
                     dedupe_key=ledger.new_key())
    db.add(tx)
    s.end_date = on
    db.flush()
    return tx


def delete(db: Session, loan: Loan) -> int:
    s = loan.series
    gone = series.occurrences(db, s)
    for t in gone:
        db.delete(t)
    db.delete(s)
    db.flush()
    return len(gone)


def accounts_ok(acc: Account) -> bool:
    return acc.kind in LIQUID_KINDS
