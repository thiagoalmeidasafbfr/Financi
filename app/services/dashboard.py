"""Início: a foto do mês em uma chamada (saldo, disponível, previsto, mês atual × anteriores, próximos vencimentos,
consignados)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..models import Transaction
from . import budgets, cards, ledger, loans, reports, scope

UPCOMING_DAYS = 10


def dashboard(db: Session, person, today: date) -> dict:
    accs = scope.accounts(db, person)
    bal = ledger.balances(db, accs)
    liquid = scope.liquid(accs)
    ids = scope.account_ids(db, person)
    m0, me = dates.month_start(today), dates.month_end(today)

    proj = reports.projection(db, person, 1, today)["months"][0]
    saldo = sum((bal[a.id] for a in liquid), ZERO)

    hist_start = dates.add_months(m0, -6)
    data = reports.flows(db, hist_start, me, ids)
    history = []
    for i in range(6, -1, -1):
        m = dates.add_months(m0, -i)
        v = data.get(m, {"receitas": ZERO, "despesas": ZERO})
        history.append({"month": m, "receitas": v["receitas"], "despesas": v["despesas"], "resultado": v["receitas"] - v["despesas"]})
    current, previous = history[-1], history[-2]
    last3 = history[-4:-1]

    q = select(
        func.coalesce(func.sum(case((Transaction.kind == "receita", Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.kind == "despesa", Transaction.amount), else_=0)), 0),
    ).where(Transaction.date >= m0, Transaction.date <= me, Transaction.paid_at.is_not(None))
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    rec_paid, desp_paid = db.execute(q).one()

    # mesmo período do mês passado (até o mesmo dia), para comparar o ritmo de gastos
    prev_start = dates.add_months(m0, -1)
    prev_cut = dates.day_in_month(prev_start, today.day)
    q2 = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.kind == "despesa", Transaction.date >= prev_start, Transaction.date <= prev_cut)
    q3 = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.kind == "despesa", Transaction.date >= m0, Transaction.date <= today)
    if ids is not None:
        q2, q3 = q2.where(Transaction.account_id.in_(ids)), q3.where(Transaction.account_id.in_(ids))

    card_list = [a for a in accs if a.is_card]
    due = func.coalesce(Transaction.due_date, Transaction.date)
    # os atrasados têm aviso próprio; aqui só o que vence de hoje até UPCOMING_DAYS
    pending_q = ledger.query(db, {"person": person, "status": "pendente"}, today).where(
        due >= today, due <= today + timedelta(days=UPCOMING_DAYS))
    if card_list:  # no cartão o que importa é a fatura (listada à parte)
        pending_q = pending_q.where(Transaction.account_id.notin_([c.id for c in card_list]))
    upcoming = list(db.scalars(pending_q.order_by(func.coalesce(Transaction.due_date, Transaction.date), Transaction.id).limit(12)))
    overdue = db.scalar(select(func.count()).select_from(
        ledger.query(db, {"person": person, "status": "atrasado"}, today).subquery()))
    review = db.scalar(select(func.count()).select_from(ledger.query(db, {"person": person, "review": True}, today).subquery()))

    invoices_soon = cards.due_by(db, [c.id for c in card_list], today + timedelta(days=UPCOMING_DAYS), today)
    names = {a.id: a.name for a in card_list}
    budget = budgets.month_view(db, m0, person, today)["totals"]
    return {
        "today": today, "month": m0,
        "saldo": saldo,
        "investimentos": sum((bal[a.id] for a in accs if a.kind == "investimento"), ZERO),
        "disponivel": saldo - proj["saidas"] - proj["faturas"],
        "previsto_fim_mes": proj["fim"],
        "a_receber": proj["entradas"], "a_pagar": proj["saidas"], "faturas": proj["faturas"], "orcamento_restante": proj["orcamento"],
        "mes": {**current, "receitas_pagas": D(rec_paid), "despesas_pagas": -D(desp_paid)},
        "comparacao": {
            "anterior": previous,
            "media_3m": {"receitas": D(sum((h["receitas"] for h in last3), ZERO) / 3),
                         "despesas": D(sum((h["despesas"] for h in last3), ZERO) / 3)},
            "gasto_ate_hoje": -D(db.scalar(q3)), "gasto_mesmo_periodo_anterior": -D(db.scalar(q2)),
        },
        "historico": history,
        "categorias": reports.categories(db, person, m0, me, until=today)["rows"][:6],
        "contas": [{"id": a.id, "name": a.name, "kind": a.kind, "institution": a.institution, "owner_id": a.owner_id,
                    "balance": bal[a.id]} for a in accs if not a.is_card],
        "cartoes": [{"account_id": c["account_id"], "name": c["name"], "current": c["current"], "to_pay": c["to_pay"],
                     "limit": c["limit"], "limit_available": c["limit_available"]} for c in cards.overview(db, card_list, today)],
        "proximos": ledger.out_many(db, upcoming, today),
        "faturas_proximas": [{**i, "card": names.get(i["account_id"])} for i in sorted(invoices_soon, key=lambda i: i["due_date"])],
        "atrasados": overdue, "revisar": review,
        "orcamento": budget,
        "alertas_orcamento": budgets.alerts(db, m0, person, today),
        "consignados": loans.summary(db, person, today),
    }
