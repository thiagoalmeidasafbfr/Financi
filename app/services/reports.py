"""Relatórios e projeção. Definições usadas em todas as telas (Início, Lançamentos, Relatórios, Planejamento):

  • receitas/despesas de um período = lançamentos de receita/despesa pela competência (data), pagos ou não;
    transferências e pagamentos de fatura ficam de fora; compra no cartão conta na data da compra (parcela, no mês dela);
  • saldo = contas correntes, poupança e carteira (investimentos à parte), só o que já foi efetivado;
  • projeção do mês = saldo + a receber − a pagar (vencimento no mês; os atrasados entram no mês atual)
    − faturas a vencer − o que ainda falta gastar do orçamento.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..models import Account, Transaction
from . import budgets, cards, ledger, scope


def flows(db: Session, start: date, end: date, account_ids: list[int] | None) -> dict[date, dict[str, Decimal]]:
    """Receitas e despesas por mês (competência) entre start e end."""
    q = select(Transaction.date, Transaction.kind, func.sum(Transaction.amount)).where(
        Transaction.kind != "transferencia", Transaction.date >= start, Transaction.date <= end
    ).group_by(Transaction.date, Transaction.kind)
    if account_ids is not None:
        q = q.where(Transaction.account_id.in_(account_ids))
    out: dict[date, dict[str, Decimal]] = defaultdict(lambda: {"receitas": ZERO, "despesas": ZERO})
    for d, kind, v in db.execute(q):
        m = dates.month_start(d)
        if kind == "receita":
            out[m]["receitas"] += D(v)
        else:
            out[m]["despesas"] -= D(v)
    return out


def summary(db: Session, person, start: date, end: date, by: str = "month") -> dict:
    start, end = dates.month_start(start), dates.month_end(end)
    data = flows(db, start, end, scope.account_ids(db, person))
    buckets: dict[date, dict[str, Decimal]] = {}
    m = start
    while m <= end:
        key = date(m.year, 1, 1) if by == "year" else m
        b = buckets.setdefault(key, {"receitas": ZERO, "despesas": ZERO})
        b["receitas"] += data[m]["receitas"] if m in data else ZERO
        b["despesas"] += data[m]["despesas"] if m in data else ZERO
        m = dates.add_months(m, 1)
    rows = [{"period": k, **v, "resultado": v["receitas"] - v["despesas"]} for k, v in sorted(buckets.items())]
    rec = sum((r["receitas"] for r in rows), ZERO)
    desp = sum((r["despesas"] for r in rows), ZERO)
    n = len(rows) or 1
    return {"by": by, "rows": rows,
            "totals": {"receitas": rec, "despesas": desp, "resultado": rec - desp},
            "average": {"receitas": D(rec / n), "despesas": D(desp / n), "resultado": D((rec - desp) / n)}}


def categories(db: Session, person, start: date, end: date, kind: str = "despesa", until: date | None = None) -> dict:
    """Total por categoria principal (com as subcategorias) e comparação com o período anterior de mesmo tamanho.

    Com `until` dentro de um mês em andamento, a comparação é justa: até esse dia (to_date) contra o mês anterior até o
    mesmo dia (previous). O total continua sendo o do mês inteiro, com o que já está agendado.
    """
    ids = scope.account_ids(db, person)
    cats = scope.categories(db)
    months = dates.months_between(start, end) + 1
    prev_start = dates.add_months(dates.month_start(start), -months)
    prev_end = dates.month_end(dates.add_months(dates.month_start(start), -1))
    partial = until is not None and months == 1 and start <= until < end
    if partial:
        prev_end = dates.day_in_month(prev_start, until.day)
    now = budgets.spent_by_category(db, start, end, ids, kind)
    to_date = budgets.spent_by_category(db, start, until, ids, kind) if partial else now
    before = budgets.spent_by_category(db, prev_start, prev_end, ids, kind)
    rows: dict[int | None, dict] = {}
    for source, field in ((now, "total"), (to_date, "to_date"), (before, "previous")):
        for cid, v in source.items():
            top = scope.top_level(cats, cid)
            r = rows.setdefault(top, {"category_id": top, "name": cats[top].name if top in cats else "Sem categoria",
                                      "total": ZERO, "to_date": ZERO, "previous": ZERO, "children": {}})
            r[field] += v
            if cid is not None and cid != top:
                ch = r["children"].setdefault(cid, {"category_id": cid, "name": cats[cid].name, "total": ZERO, "to_date": ZERO,
                                                    "previous": ZERO})
                ch[field] += v
    total = sum((r["total"] for r in rows.values()), ZERO)
    out = []
    for r in rows.values():
        if not r["total"] and not r["previous"]:
            continue
        r["children"] = sorted(r["children"].values(), key=lambda c: -c["total"])
        r["pct"] = float(r["total"] / total) if total > 0 else 0.0
        r["delta"] = r["total"] - r["previous"]
        out.append(r)
    out.sort(key=lambda r: -r["total"])
    return {"kind": kind, "start": start, "end": end, "total": total, "previous_total": sum((r["previous"] for r in out), ZERO),
            "to_date_total": sum((r["to_date"] for r in out), ZERO), "partial": partial,
            "previous_start": prev_start, "previous_end": prev_end, "rows": out}


def liquid_accounts(db: Session, person) -> list[Account]:
    return scope.liquid(scope.accounts(db, person))


def balance_history(db: Session, person, months: int, today: date) -> list[dict]:
    """Saldo (contas correntes, poupança e carteira) no fim de cada um dos últimos meses e hoje."""
    accs = liquid_accounts(db, person)
    current = sum(ledger.balances(db, accs).values(), ZERO)
    first = dates.add_months(today, -(months - 1))
    after: dict[date, Decimal] = defaultdict(lambda: ZERO)
    if accs:
        q = select(Transaction.paid_at, func.sum(Transaction.amount)).where(
            Transaction.account_id.in_([a.id for a in accs]), Transaction.paid_at.is_not(None),
            Transaction.paid_at >= first).group_by(Transaction.paid_at)
        for d, v in db.execute(q):
            after[dates.month_start(d)] += D(v)
    out = []
    m = dates.month_start(today)
    balance = current
    for _ in range(months):  # de hoje para trás: o saldo no fim do mês anterior = saldo − o que foi efetivado no mês
        out.append({"month": m, "balance": balance})
        balance -= after.get(m, ZERO)
        m = dates.add_months(m, -1)
    return list(reversed(out))


def projection(db: Session, person, months: int, today: date, with_budget: bool | None = None) -> dict:
    """Saldo previsto no fim de cada mês, do atual em diante."""
    accs = scope.accounts(db, person)
    liquid = scope.liquid(accs)
    liquid_ids = {a.id for a in liquid}
    card_ids = [a.id for a in accs if a.is_card]
    start_balance = sum(ledger.balances(db, liquid).values(), ZERO)
    m0 = dates.month_start(today)
    last = dates.month_end(dates.add_months(m0, months - 1))
    with_budget = scope.normalize(person) == scope.ALL if with_budget is None else with_budget

    rows = [{"month": dates.add_months(m0, i), "entradas": ZERO, "saidas": ZERO, "faturas": ZERO, "orcamento": ZERO}
            for i in range(months)]

    def index(d: date) -> int | None:
        i = dates.months_between(m0, d)
        return max(i, 0) if i < months else None  # atrasado entra no mês atual

    if liquid_ids:
        due = func.coalesce(Transaction.due_date, Transaction.date)
        pend = db.execute(select(due, Transaction.amount, Transaction.transfer_id, Transaction.kind).where(
            Transaction.account_id.in_(liquid_ids), Transaction.paid_at.is_(None), due <= last)).all()
        transfers = {tid for _, _, tid, _ in pend if tid}
        inside: set[str] = set()
        if transfers:  # transferência entre duas contas do saldo não muda o total
            rows_ = db.execute(select(Transaction.transfer_id, Transaction.account_id).where(Transaction.transfer_id.in_(transfers))).all()
            sides: dict[str, list[int]] = defaultdict(list)
            for tid, aid in rows_:
                sides[tid].append(aid)
            inside = {tid for tid, aids in sides.items() if len(aids) > 1 and all(a in liquid_ids for a in aids)}
            to_cards = {tid for tid, aids in sides.items() if any(a in card_ids for a in aids)}
        else:
            to_cards = set()
        for d, amount, tid, _kind in pend:
            i = index(d)
            if i is None or tid in inside or tid in to_cards:  # pagamento de fatura agendado: conta na fatura
                continue
            v = D(amount)
            if v > 0:
                rows[i]["entradas"] += v
            else:
                rows[i]["saidas"] -= v
    for inv in cards.due_by(db, card_ids, last, today):
        i = index(inv["due_date"])
        if i is not None:
            rows[i]["faturas"] += inv["remaining"]
    if with_budget:
        left = budgets.remainders(db, [r["month"] for r in rows], scope.account_ids(db, person))
        for r in rows:
            r["orcamento"] = left[r["month"]]
    balance = start_balance
    for r in rows:
        r["inicio"] = balance
        balance = balance + r["entradas"] - r["saidas"] - r["faturas"] - r["orcamento"]
        r["fim"] = balance
    return {"saldo_atual": start_balance, "com_orcamento": with_budget, "months": rows}


def export_csv(db: Session, filters: dict, today: date) -> str:
    q = ledger.query(db, filters, today).order_by(Transaction.date, Transaction.id)
    txs = list(db.scalars(q))
    items = ledger.out_many(db, txs, today)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Data", "Vencimento", "Pago em", "Situação", "Tipo", "Descrição", "Categoria", "Subcategoria", "Conta",
                "Valor", "Parcela", "Observação"])
    for t in items:
        cat, sub = (t["parent"], t["category"]) if t["parent"] else (t["category"], "")
        parcel = f"{t['installment_n']}/{t['installment_total']}" if t["installment_n"] else ""
        w.writerow([t["date"].strftime("%d/%m/%Y"), t["due_date"].strftime("%d/%m/%Y") if t["due_date"] else "",
                    t["paid_at"].strftime("%d/%m/%Y") if t["paid_at"] else "", t["status"], t["kind"], t["description"],
                    cat or "", sub or "", t["account"] or "", f"{t['amount']:.2f}".replace(".", ","), parcel, t["notes"] or ""])
    return "\ufeff" + buf.getvalue()  # BOM: o Excel abre com acentos
