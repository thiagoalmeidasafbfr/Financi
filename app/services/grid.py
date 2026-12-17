"""Mês a mês: o planejamento como planilha — uma linha por recorrência, parcela, empréstimo ou conta agendada,
uma coluna por mês (do atual em diante), mais a coluna “Em atraso”.

Cada célula traz os lançamentos que a formam: com um só lançamento, a tela edita o valor ali mesmo (só naquele mês
ou daquele mês em diante, pelas regras de ledger.update); com vários, abre a lista. O valor é por competência
(a data do lançamento, inclusive no cartão). A linha “Saldo previsto” é a mesma da Projeção (reports.projection):
contas hoje + o que falta entrar e sair, faturas no vencimento e o orçamento ainda não gasto.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..integrations.text import normalize_description
from ..models import Account, Series, Transaction
from . import reports, scope

MAX_MONTHS = 12  # recorrências sem fim são geradas até 12 meses à frente (series.HORIZON_MONTHS)

SECTIONS = (
    ("entradas", "Entradas"),
    ("fixas", "Contas fixas"),
    ("parcelas", "Parcelas e empréstimos"),
    ("agendadas", "Contas agendadas"),
    ("dia_a_dia", "Gastos do dia a dia"),
)
OUTFLOWS = ("fixas", "parcelas", "agendadas", "dia_a_dia")


class _Row:
    __slots__ = ("key", "section", "label", "meta", "cells", "late", "order")

    def __init__(self, key: str, section: str, label: str, meta: dict, months: int, order=None):
        self.key, self.section, self.label, self.meta = key, section, label, meta
        self.cells: list[dict | None] = [None] * months
        self.late: dict | None = None
        self.order = order

    @staticmethod
    def _add(cell: dict | None, value: Decimal, tid: int, paid: bool) -> dict:
        cell = cell or {"v": ZERO, "ids": [], "paid": 0}
        cell["v"] += value
        cell["ids"].append(tid)
        cell["paid"] += 1 if paid else 0
        return cell

    def add(self, i: int | None, value: Decimal, tid: int, paid: bool) -> None:
        if i is None:
            self.late = self._add(self.late, value, tid, paid)
        else:
            self.cells[i] = self._add(self.cells[i], value, tid, paid)

    def out(self) -> dict:
        return {"key": self.key, "label": self.label, **self.meta, "late": self.late, "cells": self.cells,
                "total": sum((c["v"] for c in self.cells if c), ZERO)}


def month_grid(db: Session, person, today: date, months: int = 12) -> dict:
    months = max(1, min(int(months), MAX_MONTHS))
    m0 = dates.month_start(today)
    last = dates.month_end(dates.add_months(m0, months - 1))
    ids = scope.account_ids(db, person)
    accounts = {a.id: a for a in db.scalars(select(Account))}
    series_info = {s.id: s for s in db.scalars(select(Series))}
    cats = scope.categories(db)

    q = select(Transaction.id, Transaction.date, Transaction.kind, Transaction.amount, Transaction.series_id,
               Transaction.paid_at, Transaction.description, Transaction.category_id, Transaction.account_id).where(
        Transaction.kind != "transferencia", Transaction.date <= last,
        or_(Transaction.date >= m0, and_(Transaction.paid_at.is_(None), Transaction.date < m0)))
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))

    rows: dict[str, _Row] = {}

    def row(key: str, section: str, label: str, meta: dict, order=None) -> _Row:
        r = rows.get(key)
        if r is None:
            r = rows[key] = _Row(key, section, label, meta, months, order)
        return r

    for tid, d, kind, amount, sid, paid_at, desc, cid, aid in db.execute(q):
        i = dates.months_between(m0, d) if d >= m0 else None
        if i is None and accounts[aid].is_card:
            continue  # no cartão a compra vale na data: não fica “em atraso”
        value = D(amount) if kind == "receita" else -D(amount)
        s = series_info.get(sid) if sid else None
        if s is not None:
            section = "entradas" if s.tx_kind == "receita" else "fixas" if s.kind == "recorrente" else "parcelas"
            r = row(f"s{s.id}", section, s.description, {
                "type": "series", "series_id": s.id, "series_kind": s.kind, "tx_kind": s.tx_kind,
                "account_id": s.account_id, "category_id": s.category_id, "amount": D(s.amount),
                "frequency": s.frequency, "editable": True})
        elif paid_at is None:
            section = "entradas" if kind == "receita" else "agendadas"
            r = row(f"a:{kind}:{normalize_description(desc)}", section, desc, {
                "type": "scheduled", "tx_kind": kind, "account_id": aid, "category_id": cid, "editable": True})
        elif kind == "receita":
            r = row("outras-entradas", "entradas", "Outras entradas", {"type": "group", "tx_kind": kind, "editable": False},
                    order=(1, 0, ""))
        else:
            top = scope.top_level(cats, cid)
            c = cats.get(top) if top is not None else None
            r = row(f"c{top or 0}", "dia_a_dia", c.name if c else "Sem categoria", {
                "type": "category", "tx_kind": kind, "category_id": top, "editable": False},
                order=(0, c.sort_order if c else 10**6, c.name if c else ""))
        r.add(i, value, tid, paid_at is not None)

    proj = reports.projection(db, person, months, today)
    budget_left = [r["orcamento"] for r in proj["months"]]

    sections = []
    for key, title in SECTIONS:
        items = [r for r in rows.values() if r.section == key]
        items.sort(key=lambda r: r.order if r.order is not None else (0, 0, r.label.casefold()))
        sections.append({"key": key, "title": title, "rows": [r.out() for r in items],
                         "totals": _sum([r.cells for r in items], months), "late": _late(items)})

    def total(keys) -> list[Decimal]:
        return [sum((s["totals"][i] for s in sections if s["key"] in keys), ZERO) for i in range(months)]

    entradas = total(("entradas",))
    saidas = [v + b for v, b in zip(total(OUTFLOWS), budget_left, strict=True)]
    return {
        "today": today, "months": [dates.add_months(m0, i) for i in range(months)],
        "sections": sections,
        "budget": budget_left if any(budget_left) else None,
        "totals": {
            "entradas": entradas, "saidas": saidas,
            "resultado": [e - s for e, s in zip(entradas, saidas, strict=True)],
            "late_entradas": next(s["late"] for s in sections if s["key"] == "entradas"),
            "late_saidas": sum((s["late"] for s in sections if s["key"] in OUTFLOWS), ZERO),
            "saldo": [r["fim"] for r in proj["months"]],
        },
        "saldo_atual": proj["saldo_atual"],
    }


def _sum(cells: list[list[dict | None]], months: int) -> list[Decimal]:
    out = [ZERO] * months
    for row in cells:
        for i, c in enumerate(row):
            if c:
                out[i] += c["v"]
    return out


def _late(items: list[_Row]) -> Decimal:
    return sum((r.late["v"] for r in items if r.late), ZERO)

