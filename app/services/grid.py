"""Mês a mês: o planejamento como planilha — uma linha por recorrência, parcela, empréstimo ou conta agendada,
uma coluna por mês (do atual em diante), mais a coluna “Em atraso”.

Cada célula traz os lançamentos que a formam: com um só lançamento, a tela edita o valor ali mesmo (só naquele mês
ou daquele mês em diante, pelas regras de ledger.update); com vários, abre a lista. O valor é por competência
(a data do lançamento, inclusive no cartão). A linha “Saldo previsto” é a mesma da Projeção (reports.projection):
contas hoje + o que falta entrar e sair, faturas no vencimento e o orçamento ainda não gasto.

Cada linha tem um lugar automático (a seção pelo tipo: recorrência em Contas fixas, parcelamento em Parcelas…), e a
pessoa pode movê-la para outra seção ou para um grupo seu (GridGroup): uma seção nova da tabela ou um subgrupo dentro
de uma seção, com subtotal. Grupo de saídas só recebe saídas, e de entradas só entradas, para os totais fecharem.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Conflict, Invalid, NotFound
from ..core.money import ZERO, D
from ..integrations.text import normalize_description
from ..models import GRID_FLOWS, Account, GridGroup, GridPlacement, Series, Transaction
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
TITLES = dict(SECTIONS)
FLOW = {"entradas": "entrada", **{k: "saida" for k in OUTFLOWS}}
ROW_KEY = re.compile(r"s\d+|a:(despesa|receita):.*|c\d+|outras-entradas")


class _Row:
    __slots__ = ("key", "section", "home", "group", "label", "meta", "cells", "late", "order")

    def __init__(self, key: str, section: str, label: str, meta: dict, months: int, order=None):
        self.key, self.section, self.home, self.label, self.meta = key, section, section, label, meta
        self.group: int | None = None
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
        return {"key": self.key, "label": self.label, **self.meta, "home": self.home, "group_id": self.group,
                "late": self.late, "cells": self.cells, "total": sum((c["v"] for c in self.cells if c), ZERO)}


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
    groups = list(db.scalars(select(GridGroup).order_by(GridGroup.sort_order, GridGroup.id)))
    by_id = {g.id: g for g in groups}
    placed = {p.row_key: p for p in db.scalars(select(GridPlacement))}

    def row(key: str, section: str, label: str, meta: dict, order=None) -> _Row:
        r = rows.get(key)
        if r is None:
            r = rows[key] = _Row(key, section, label, meta, months, order)
            _place(r, placed.get(key), by_id)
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

    def ordered(items: list[_Row]) -> list[_Row]:
        return sorted(items, key=lambda r: r.order if r.order is not None else (0, 0, r.label.casefold()))

    def block(key: str, title: str, flow: str, inner: list[GridGroup], extra: dict) -> dict:
        items = [r for r in rows.values() if r.section == key]
        loose = ordered([r for r in items if r.group is None or key[0] == "g"])
        subs = []
        for g in inner:
            mine = ordered([r for r in items if r.group == g.id])
            loose += mine
            subs.append({"id": g.id, "name": g.name, "totals": _sum([r.cells for r in mine], months), "late": _late(mine)})
        return {"key": key, "title": title, "flow": flow, **extra, "rows": [r.out() for r in loose], "groups": subs,
                "totals": _sum([r.cells for r in items], months), "late": _late(items)}

    def own(flow: str) -> list[dict]:
        return [block(f"g{g.id}", g.name, flow, [], {"group_id": g.id, "custom": True})
                for g in groups if g.section is None and g.flow == flow]

    sections = []
    for key, title in SECTIONS:
        if key == "dia_a_dia":
            sections += own("saida")  # as seções novas de saídas ficam antes do dia a dia (que tem o orçamento)
        sections.append(block(key, title, FLOW[key], [g for g in groups if g.section == key], {}))
        if key == "entradas":
            sections += own("entrada")

    def total(flow: str) -> list[Decimal]:
        return [sum((s["totals"][i] for s in sections if s["flow"] == flow), ZERO) for i in range(months)]

    entradas = total("entrada")
    saidas = [v + b for v, b in zip(total("saida"), budget_left, strict=True)]
    return {
        "today": today, "months": [dates.add_months(m0, i) for i in range(months)],
        "sections": sections,
        "groups": [{"id": g.id, "name": g.name, "section": g.section, "flow": g.flow} for g in groups],
        "budget": budget_left if any(budget_left) else None,
        "totals": {
            "entradas": entradas, "saidas": saidas,
            "resultado": [e - s for e, s in zip(entradas, saidas, strict=True)],
            "late_entradas": sum((s["late"] for s in sections if s["flow"] == "entrada"), ZERO),
            "late_saidas": sum((s["late"] for s in sections if s["flow"] == "saida"), ZERO),
            "saldo": [r["fim"] for r in proj["months"]],
        },
        "saldo_atual": proj["saldo_atual"],
    }


def _place(r: _Row, p: GridPlacement | None, groups: dict[int, GridGroup]) -> None:
    """Põe a linha onde a pessoa a deixou (se o lugar ainda existe e soma do mesmo lado: entradas ou saídas)."""
    if p is None:
        return
    g = groups.get(p.group_id) if p.group_id else None
    if g is not None and g.flow == FLOW[r.home]:
        r.section, r.group = (g.section or f"g{g.id}"), g.id
    elif g is None and p.section in FLOW and FLOW[p.section] == FLOW[r.home]:
        r.section = p.section


def _sum(cells: list[list[dict | None]], months: int) -> list[Decimal]:
    out = [ZERO] * months
    for row in cells:
        for i, c in enumerate(row):
            if c:
                out[i] += c["v"]
    return out


def _late(items: list[_Row]) -> Decimal:
    return sum((r.late["v"] for r in items if r.late), ZERO)



# ---------------------------------------------------------------- grupos e lugar das linhas
def home(db: Session, key: str) -> str:
    """A seção automática de uma linha, pela chave (a mesma regra de month_grid)."""
    if not isinstance(key, str) or not ROW_KEY.fullmatch(key):
        raise Invalid("Linha da tabela desconhecida")
    if key[0] == "s":
        s = db.get(Series, int(key[1:]))
        if s is None:
            raise NotFound("Recorrência não encontrada")
        return "entradas" if s.tx_kind == "receita" else "fixas" if s.kind == "recorrente" else "parcelas"
    if key.startswith("a:"):
        return "entradas" if key.startswith("a:receita:") else "agendadas"
    return "entradas" if key == "outras-entradas" else "dia_a_dia"


def get_group(db: Session, gid: int) -> GridGroup:
    g = db.get(GridGroup, gid)
    if g is None:
        raise NotFound("Grupo não encontrado")
    return g


def _wrong_side(flow: str) -> Invalid:
    return Invalid("Entradas só vão para grupos de entradas" if flow == "entrada" else "Saídas só vão para grupos de saídas")


def place(db: Session, key: str, section: str | None = None, group_id: int | None = None) -> None:
    """Move a linha para uma seção ou um grupo; sem nenhum dos dois (ou para a própria seção), volta ao lugar automático."""
    auto = home(db, key)
    p = db.get(GridPlacement, key)
    target: tuple[str | None, int | None] | None = None
    if group_id:
        g = get_group(db, group_id)
        if g.flow != FLOW[auto]:
            raise _wrong_side(FLOW[auto])
        target = (None, g.id)
    elif section:
        if section not in FLOW:
            raise Invalid("Seção desconhecida")
        if FLOW[section] != FLOW[auto]:
            raise _wrong_side(FLOW[auto])
        target = (section, None) if section != auto else None
    if target is None:
        if p is not None:
            db.delete(p)
    elif p is None:
        db.add(GridPlacement(row_key=key, section=target[0], group_id=target[1]))
    else:
        p.section, p.group_id = target
    db.flush()


def save_group(db: Session, data: dict, g: GridGroup | None = None) -> GridGroup:
    """Cria ou muda um grupo: nome, onde fica (uma seção, ou seção própria) e, se vier, quais linhas ficam nele."""
    name = " ".join(str(data.get("name") if "name" in data else (g.name if g else "")).split())
    if not name:
        raise Invalid("Dê um nome ao grupo")
    if len(name) > 60:
        raise Invalid("Nome do grupo muito longo")
    section = data["section"] if "section" in data else (g.section if g else None)
    section = section or None
    if section is not None and section not in FLOW:
        raise Invalid("Seção desconhecida")
    flow = FLOW[section] if section else data.get("flow") or (g.flow if g else "saida")
    if flow not in GRID_FLOWS:
        raise Invalid("Escolha entre entradas e saídas")
    if g is not None and flow != g.flow:
        raise Invalid("Um grupo de saídas não vira de entradas (nem o contrário); crie outro grupo")
    for other in db.scalars(select(GridGroup).where(GridGroup.flow == flow)):
        if other is not g and other.section == section and other.name.casefold() == name.casefold():
            raise Conflict(f"Já existe um grupo “{other.name}” {f'em {TITLES[section]}' if section else 'na tabela'}")
    if g is None:
        g = GridGroup(name=name, section=section, flow=flow,
                      sort_order=(db.scalar(select(func.max(GridGroup.sort_order))) or 0) + 1)
        db.add(g)
    else:
        g.name, g.section = name, section
    db.flush()
    if data.get("keys") is not None:
        keys = list(dict.fromkeys(data["keys"]))
        for p in db.scalars(select(GridPlacement).where(GridPlacement.group_id == g.id)):
            if p.row_key not in keys:
                db.delete(p)
        db.flush()
        for key in keys:
            place(db, key, group_id=g.id)
    return g


def delete_group(db: Session, g: GridGroup) -> int:
    """Apaga o grupo; as linhas dele voltam ao lugar automático. Devolve quantas voltaram."""
    n = db.execute(delete(GridPlacement).where(GridPlacement.group_id == g.id)).rowcount or 0
    db.delete(g)
    db.flush()
    return n
