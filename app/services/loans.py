"""Empréstimos, consignados, financiamentos e acordos: as parcelas (série do tipo empréstimo), o saldo devedor e a quitação.

Saldo devedor = valor presente das parcelas que faltam pela taxa do contrato (parcela / (1 + i)^(dias/30));
sem a taxa do contrato, pelo custo efetivo calculado com o valor recebido; sem os dois, a soma das parcelas.
Quitar numa data cobre as parcelas daquela data em diante (e as atrasadas); as que vencem antes saem normalmente.
A simulação mostra o desembolso, a economia de juros, o alívio no caixa (as parcelas que deixam de sair) e o saldo
previsto com e sem a quitação."""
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
from . import ledger, reports, scope, series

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


def implied_rate(principal, installment, total: int | None, first_due: date | None, received_on: date | None = None) -> float | None:
    """Custo efetivo ao mês: a taxa que iguala o valor recebido às parcelas, nas datas delas (inclui IOF e tarifas que
    ficaram com o banco). Sem a data do crédito, supõe um mês antes da 1ª parcela."""
    if principal in (None, "") or not total or not first_due:
        return None
    p, a = float(principal), float(installment)
    if p <= 0 or a <= 0:
        return None
    if a * total <= p + 0.005:
        return 0.0
    if received_on and received_on < first_due:
        times = [(dates.shift_months(first_due, k) - received_on).days / 30 for k in range(total)]
    else:
        times = [k + 1 for k in range(total)]

    def pv(i: float) -> float:
        return sum(a / (1 + i) ** t for t in times)

    lo, hi = 0.0, 1.0
    if pv(hi) > p:
        return None  # parcelas desproporcionais ao valor recebido: não dá para calcular
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if pv(mid) > p else (lo, mid)
    return (lo + hi) / 2


def annual(rate: float | None) -> float | None:
    return (1 + rate) ** 12 - 1 if rate is not None else None


def _implied(loan: Loan) -> float | None:
    s = loan.series
    return implied_rate(loan.principal, s.amount, s.count, s.start_date, loan.contracted_on)


def effective_rate(loan: Loan) -> float | None:
    """A taxa usada nos cálculos: a do contrato; sem ela, o custo efetivo pelo valor recebido."""
    return loan.monthly_rate or _implied(loan) or None


def _due(t: Transaction) -> date:
    return t.due_date or t.date


def payoff_items(pending: list[Transaction], on: date, today: date) -> list[Transaction]:
    """O que a quitação em `on` cobre: as parcelas daquela data em diante e as atrasadas.
    As que vencem entre hoje e a data saem normalmente (desconto em folha, débito)."""
    return [t for t in pending if _due(t) >= on or _due(t) < today]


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
                informed_balance=informed, notes=(data.get("notes") or "").strip() or None,
                principal=_principal(data.get("principal")), contracted_on=data.get("contracted_on"))
    db.add(loan)
    db.flush()
    return loan


def _principal(value) -> Decimal | None:
    if value in (None, ""):
        return None
    v = D(value)
    if v <= 0:
        raise Invalid("Valor recebido: informe um valor positivo")
    return v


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
    if "principal" in data:
        loan.principal = _principal(data["principal"])
    if "contracted_on" in data:
        loan.contracted_on = data["contracted_on"]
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
    implied = _implied(loan)
    rate = loan.monthly_rate or implied or None
    balance = present_value(pending_all, rate, today)
    total_left = sum((abs(D(t.amount)) for t in pending_all), ZERO)
    overdue = [t for t in pending_all if (t.due_date or t.date) < today]
    nxt = min((t.due_date or t.date for t in pending_all), default=None)
    end = max((t.date for t in items), default=None)
    pct = lambda r: round(r * 100, 4) if r is not None else None  # noqa: E731
    total_cost = D(s.amount) * s.count if s.count else None
    principal = D(loan.principal) if loan.principal is not None else None
    return {
        "id": loan.id, "series_id": s.id, "name": s.description, "loan_kind": loan.loan_kind, "creditor": loan.creditor,
        "installment": D(s.amount), "monthly_rate": pct(loan.monthly_rate) if loan.monthly_rate else None,
        "implied_rate": pct(implied), "rate": pct(rate), "annual_rate": pct(annual(rate)),
        "rate_source": "contrato" if loan.monthly_rate else "valor recebido" if rate else None,
        "principal": principal, "contracted_on": loan.contracted_on, "first_due": s.start_date,
        "total_cost": total_cost, "total_interest": total_cost - principal if total_cost is not None and principal is not None else None,
        "total": s.count, "paid": max(paid, 0), "remaining": len(pending), "overdue": len(overdue),
        "balance": balance, "total_left": total_left, "interest_left": max(total_left - balance, ZERO),
        "next_due": nxt, "end_date": end, "account_id": s.account_id, "category_id": s.category_id,
        "informed_balance": D(loan.informed_balance) if loan.informed_balance is not None else None, "notes": loan.notes,
        "payoff": {"date": payoff.date, "amount": abs(D(payoff.amount)), "paid": payoff.paid_at is not None} if payoff else None,
        "active": bool(pending_all),
    }


def _load(db: Session, person) -> tuple[list[Loan], dict[int, list[Transaction]]]:
    loans = list(db.scalars(select(Loan).options(selectinload(Loan.series))))
    ids = scope.account_ids(db, person)
    if ids is not None:
        loans = [ln for ln in loans if ln.series.account_id in ids]
    by_series: dict[int, list[Transaction]] = {ln.series_id: [] for ln in loans}
    if by_series:
        for t in db.scalars(select(Transaction).where(Transaction.series_id.in_(by_series)).order_by(Transaction.date)):
            by_series[t.series_id].append(t)
    return loans, by_series


def monthly_income(db: Session, person, today: date) -> Decimal:
    """Entradas previstas por mês: a média dos próximos 3 meses (salário e outras receitas lançadas ou recorrentes)."""
    m0 = dates.month_start(today)
    q = select(Transaction.amount).where(Transaction.kind == "receita", Transaction.date >= m0,
                                         Transaction.date <= dates.month_end(dates.add_months(m0, 2)))
    ids = scope.account_ids(db, person)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    return D(sum((D(v) for v in db.scalars(q)), ZERO) / 3)


SCHEDULE_MONTHS = 24


def summary(db: Session, person, today: date) -> dict | None:
    """Para o Início: quantos contratos ativos, quanto sai por mês e quanto custa quitar tudo hoje."""
    loans, by_series = _load(db, person)
    active = [x for x in (_status(ln, by_series[ln.series_id], today) for ln in loans) if x["active"]]
    if not active:
        return None
    return {"count": len(active), "monthly": sum((x["installment"] for x in active if x["remaining"]), ZERO),
            "balance": sum((x["balance"] for x in active), ZERO)}


def overview(db: Session, person, today: date) -> dict:
    loans, by_series = _load(db, person)
    items = [_status(ln, by_series[ln.series_id], today) for ln in loans]
    items.sort(key=lambda x: (not x["active"], -(x["rate"] or 0), x["name"]))
    active = [x for x in items if x["active"]]
    month_end = dates.month_end(today)
    monthly = sum((x["installment"] for x in active if x["remaining"]), ZERO)
    income = monthly_income(db, person, today)
    # parcelas por mês daqui para a frente: o alívio natural, quando cada contrato termina
    m0 = dates.month_start(today)
    schedule = [ZERO] * SCHEDULE_MONTHS
    for ts in by_series.values():
        for t in ts:
            i = dates.months_between(m0, t.date)
            if t.installment_n is not None and 0 <= i < SCHEDULE_MONTHS:
                schedule[i] += abs(D(t.amount))
    reliefs = sorted(({"id": x["id"], "name": x["name"], "amount": x["installment"], "last": x["end_date"],
                       "from_month": dates.add_months(x["end_date"], 1)} for x in active if x["remaining"] and x["end_date"]),
                     key=lambda r: r["last"])
    return {
        "loans": items,
        "balance": sum((x["balance"] for x in active), ZERO),
        "monthly": monthly,
        "interest_left": sum((x["interest_left"] for x in active), ZERO),
        "total_left": sum((x["total_left"] for x in active), ZERO),
        "end_date": max((x["end_date"] for x in active if x["end_date"]), default=None),
        "income": income,
        "share": round(float(monthly / income) * 100, 1) if income > 0 else None,
        "due_this_month": sum((abs(D(t.amount)) for ts in by_series.values() for t in ts
                               if t.paid_at is None and (t.due_date or t.date) <= month_end), ZERO),
        "schedule": [{"month": dates.add_months(m0, i), "total": v} for i, v in enumerate(schedule)],
        "reliefs": reliefs,
        # quitar primeiro o de juros mais altos (avalanche) economiza mais; o que mais libera parcela por real usado
        # (parcela ÷ saldo devedor) alivia mais o caixa; o de menor saldo (bola de neve) termina antes
        "avalanche": [x["id"] for x in active if x["rate"]],
        "relief": [x["id"] for x in sorted(active, key=lambda x: -(float(x["installment"]) / float(x["balance"] or 1)))],
        "snowball": [x["id"] for x in sorted(active, key=lambda x: x["balance"])],
    }


def _quote(loan: Loan, items: list[Transaction], on: date, today: date) -> dict | None:
    """Quanto custa quitar em `on` e o que muda: parcelas cobertas, economia e alívio por mês."""
    pending = [t for t in items if t.paid_at is None]
    covered = payoff_items(pending, on, today)
    if not covered:
        return None
    rate = effective_rate(loan)
    value = present_value(covered, rate, on)
    total = sum((abs(D(t.amount)) for t in covered), ZERO)
    before = [t for t in pending if t not in covered]
    upcoming = [t for t in covered if _due(t) >= on and t.installment_n is not None]
    return {"id": loan.id, "name": loan.series.description, "date": on, "value": value, "installments": len(covered),
            "total_left": total, "savings": max(total - value, ZERO), "has_rate": bool(rate),
            "before": len(before), "before_total": sum((abs(D(t.amount)) for t in before), ZERO),
            "relief": D(loan.series.amount) if upcoming else ZERO,
            "relief_from": dates.month_start(_due(upcoming[0])) if upcoming else None,
            "relief_until": _due(upcoming[-1]) if upcoming else None, "covered": covered}


def payoff_preview(db: Session, loan: Loan, on: date, today: date) -> dict:
    q = _quote(loan, series.occurrences(db, loan.series), on, today)
    if q is None:
        raise Invalid("Não há parcelas a pagar")
    q.pop("covered")
    return q


def simulate(db: Session, person, ids: list[int] | None, on: date, today: date, months: int = 12) -> dict:
    """Quitar um ou vários na data: desembolso, economia de juros, alívio no caixa e o saldo previsto com e sem."""
    if on < today:
        raise Invalid("Escolha hoje ou uma data futura")
    loans, by_series = _load(db, person)
    chosen = [ln for ln in loans if ids is None or ln.id in ids]
    quotes = [q for ln in chosen if (q := _quote(ln, by_series[ln.series_id], on, today))]
    value = sum((q["value"] for q in quotes), ZERO)
    total = sum((q["total_left"] for q in quotes), ZERO)
    relief = sum((q["relief"] for q in quotes), ZERO)
    # saldo previsto (o mesmo da Projeção) e como fica: sai o desembolso no mês da quitação e deixam de sair as parcelas
    months = max(3, min(months, 24))
    proj = reports.projection(db, person, months, today)
    m0 = dates.month_start(today)
    back = [ZERO] * months
    for q in quotes:
        for t in q["covered"]:
            i = max(0, dates.months_between(m0, _due(t)))  # atrasadas contam no mês atual, como na Projeção
            if i < months:
                back[i] += abs(D(t.amount))
    i_on = dates.months_between(m0, on)
    rows, running = [], ZERO
    for i, r in enumerate(proj["months"]):
        running += back[i] - (value if i == i_on else ZERO)
        rows.append({"month": r["month"], "antes": r["fim"], "depois": r["fim"] + running})
    for q in quotes:
        q.pop("covered")
    return {
        "date": on, "loans": quotes, "value": value, "total_left": total, "savings": max(total - value, ZERO),
        "relief": relief, "relief_from": min((q["relief_from"] for q in quotes if q["relief_from"]), default=None),
        "payback_months": math.ceil(float(value / relief)) if relief > 0 else None,
        "saldo_atual": proj["saldo_atual"], "months": rows,
        "lowest": min((r["depois"] for r in rows), default=None),
    }


def register_payoff(db: Session, loan: Loan, on: date, today: date, amount=None, account_id: int | None = None,
                    paid: bool = False) -> Transaction:
    """Quitação: as parcelas pendentes saem e entra um lançamento com o valor da quitação (pago ou agendado)."""
    s = loan.series
    q = _quote(loan, series.occurrences(db, s), on, today)
    if q is None:
        raise Invalid("Não há parcelas a pagar")
    value = D(amount) if amount not in (None, "") else q["value"]
    if value <= 0:
        raise Invalid("Informe o valor da quitação")
    if paid and on > today:
        raise Invalid("Quitação com data futura fica agendada: desmarque “pago”")
    acc = ledger._account(db, account_id or s.account_id)
    for t in q["covered"]:  # as que vencem antes da data continuam e saem normalmente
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
