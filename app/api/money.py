"""Cartões e faturas, recorrências, empréstimos, orçamento, metas, compromissos, Início e relatórios."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..core import dates
from ..core.errors import Invalid, NotFound
from ..db import get_session
from ..models import Series
from ..services import budgets, cards, catalog, dashboard, goals, grid, insights, ledger, loans, planning, reports, scope, series
from .deps import commit, fresh, today
from .schemas import (
    BudgetIn,
    ContributionIn,
    GoalIn,
    GridGroupIn,
    GridPlaceIn,
    InvoicePay,
    LoanIn,
    PayoffIn,
    SeriesEnd,
    SeriesPatch,
)

router = APIRouter(prefix="/api", tags=["planejamento e relatórios"], dependencies=[Depends(fresh)])


# ---------------------------------------------------------------- início
@router.get("/dashboard")
def get_dashboard(person: str | None = None, db: Session = Depends(get_session), day: date = Depends(today)):
    return dashboard.dashboard(db, person, day)


# ---------------------------------------------------------------- cartões
@router.get("/cards")
def list_cards(person: str | None = None, db: Session = Depends(get_session), day: date = Depends(today)):
    return cards.overview(db, [a for a in scope.accounts(db, person) if a.is_card], day)


@router.get("/cards/{aid}/invoices")
def card_invoices(aid: int, db: Session = Depends(get_session), day: date = Depends(today)):
    card = catalog.get_account(db, aid)
    if not card.is_card:
        raise Invalid("Esta conta não é um cartão")
    return cards.invoices(db, card, day)


@router.get("/invoices/{iid}")
def invoice(iid: int, db: Session = Depends(get_session), day: date = Depends(today)):
    inv = cards.get_invoice(db, iid)
    items = ledger.search(db, {"invoice_id": inv.id}, day, limit=2000)
    return {**cards.invoice_summary(db, inv, day), "items": items["items"]}


@router.post("/invoices/{iid}/pay")
def pay_invoice(iid: int, body: InvoicePay, db: Session = Depends(get_session), day: date = Depends(today)):
    inv = cards.get_invoice(db, iid)
    cards.pay(db, inv, body.account_id, body.amount, body.date, body.paid, day)
    db.commit()
    return cards.invoice_summary(db, inv, day)


# ---------------------------------------------------------------- recorrências e parcelamentos
def _series(db: Session, sid: int) -> Series:
    s = db.get(Series, sid)
    if s is None:
        raise NotFound("Recorrência não encontrada")
    return s


@router.get("/series")
def list_series(person: str | None = None, kind: str | None = None, db: Session = Depends(get_session),
                day: date = Depends(today)):
    q = select(Series).options(selectinload(Series.account)).order_by(Series.description)
    ids = scope.account_ids(db, person)
    if ids is not None:
        q = q.where(Series.account_id.in_(ids))
    q = q.where(Series.kind == kind) if kind else q.where(Series.kind != "emprestimo")
    return series.summaries(db, list(db.scalars(q)), day)


@router.put("/series/{sid}")
def update_series(sid: int, body: SeriesPatch, db: Session = Depends(get_session), day: date = Depends(today)):
    """Muda o modelo e as próximas ocorrências ainda não pagas (as pagas ficam como estão)."""
    s = _series(db, sid)
    first = next((t for t in series.occurrences(db, s) if t.paid_at is None and (t.invoice_id is None or t.date > day)), None)
    data = body.data()
    if first is not None:
        ledger.update(db, first.id, data, day, "next")
    else:
        if "category_id" in data:
            ledger._category(db, data["category_id"], s.tx_kind)
        series.retemplate(s, data, None, None)
    db.commit()
    return series.summaries(db, [s], day)[0]


@router.post("/series/{sid}/end")
def end_series(sid: int, body: SeriesEnd, db: Session = Depends(get_session)):
    """Encerra: as ocorrências a partir da data saem e não são mais geradas."""
    return commit(db, {"removed": series.stop(db, _series(db, sid), body.from_date)})


@router.delete("/series/{sid}")
def delete_series(sid: int, db: Session = Depends(get_session), day: date = Depends(today)):
    s = _series(db, sid)
    occ = series.occurrences(db, s)
    if not occ:
        db.delete(s)
        return commit(db, {"removed": 0})
    return commit(db, {"removed": ledger.delete(db, occ[0].id, day, "all")})


# ---------------------------------------------------------------- empréstimos
@router.get("/loans")
def list_loans(person: str | None = None, db: Session = Depends(get_session), day: date = Depends(today)):
    return loans.overview(db, person, day)


@router.get("/loans/simulate")
def simulate_payoff(on: date, ids: str | None = None, person: str | None = None, months: int = Query(12, ge=3, le=24),
                    db: Session = Depends(get_session), day: date = Depends(today)):
    """Quitar um ou vários (ids=1,2; sem ids, todos) na data: desembolso, economia, alívio no caixa e saldo previsto."""
    try:
        chosen = [int(x) for x in ids.split(",") if x.strip()] if ids else None
    except ValueError as exc:
        raise Invalid("Lista de empréstimos inválida") from exc
    return loans.simulate(db, person, chosen, on, day, months)


@router.post("/loans", status_code=201)
def create_loan(body: LoanIn, db: Session = Depends(get_session), day: date = Depends(today)):
    loan = loans.create(db, body.data(), day)
    return commit(db, {"id": loan.id})


@router.put("/loans/{lid}")
def update_loan(lid: int, body: LoanIn, db: Session = Depends(get_session), day: date = Depends(today)):
    loan = loans.update(db, loans.get(db, lid), body.data(), day)
    return commit(db, {"id": loan.id})


@router.delete("/loans/{lid}")
def delete_loan(lid: int, db: Session = Depends(get_session)):
    return commit(db, {"removed": loans.delete(db, loans.get(db, lid))})


@router.get("/loans/{lid}/payoff")
def payoff_preview(lid: int, on: date, db: Session = Depends(get_session), day: date = Depends(today)):
    return loans.payoff_preview(db, loans.get(db, lid), on, day)


@router.post("/loans/{lid}/payoff")
def payoff(lid: int, body: PayoffIn, db: Session = Depends(get_session), day: date = Depends(today)):
    tx = loans.register_payoff(db, loans.get(db, lid), body.date, day, body.amount, body.account_id, body.paid)
    db.commit()
    return ledger.out_many(db, [tx], day)[0]


# ---------------------------------------------------------------- orçamento e metas
@router.get("/budgets")
def get_budget(month: date | None = None, person: str | None = None, db: Session = Depends(get_session),
               day: date = Depends(today)):
    return budgets.month_view(db, month or day, person, day)


@router.put("/budgets")
def set_budget(body: BudgetIn, db: Session = Depends(get_session)):
    budgets.set_limit(db, body.category_id, body.amount, body.month)
    return commit(db, {"ok": True})


@router.get("/budgets/suggest")
def suggest_budget(month: date | None = None, person: str | None = None, db: Session = Depends(get_session),
                   day: date = Depends(today)):
    return budgets.suggest(db, month or day, person)


@router.get("/goals")
def list_goals(db: Session = Depends(get_session), day: date = Depends(today)):
    return goals.overview(db, day)


@router.get("/goals/capacity")
def goal_capacity(db: Session = Depends(get_session), day: date = Depends(today)):
    """Média do que sobra por mês (para sugerir o plano de uma meta)."""
    return goals.capacity(db, day)


@router.get("/goals/{gid}/history")
def goal_history(gid: int, db: Session = Depends(get_session), day: date = Depends(today)):
    """Evolução do guardado mês a mês e o ritmo dos últimos 3 meses (para a tela da meta)."""
    return goals.history(db, goals.get(db, gid), day)


@router.post("/goals", status_code=201)
def create_goal(body: GoalIn, db: Session = Depends(get_session)):
    return commit(db, {"id": goals.save(db, body.data()).id})


@router.put("/goals/{gid}")
def update_goal(gid: int, body: GoalIn, db: Session = Depends(get_session)):
    return commit(db, {"id": goals.save(db, body.data(), goals.get(db, gid)).id})


@router.delete("/goals/{gid}", status_code=204)
def delete_goal(gid: int, db: Session = Depends(get_session)):
    db.delete(goals.get(db, gid))
    commit(db)
    return Response(status_code=204)


@router.post("/goals/{gid}/contributions", status_code=201)
def contribute(gid: int, body: ContributionIn, db: Session = Depends(get_session), day: date = Depends(today)):
    return commit(db, {"id": goals.contribute(db, goals.get(db, gid), body.data(), day).id})


@router.delete("/goals/{gid}/contributions/{cid}", status_code=204)
def delete_contribution(gid: int, cid: int, db: Session = Depends(get_session)):
    goals.delete_contribution(db, goals.get(db, gid), cid)
    commit(db)
    return Response(status_code=204)


@router.get("/commitments")
def get_commitments(person: str | None = None, months: int = Query(12, ge=3, le=24), db: Session = Depends(get_session),
                    day: date = Depends(today)):
    return planning.commitments(db, person, day, months)


@router.get("/planning/grid")
def get_grid(person: str | None = None, months: int = Query(12, ge=1, le=grid.MAX_MONTHS), db: Session = Depends(get_session),
             day: date = Depends(today)):
    """Mês a mês: recorrências, parcelas e contas agendadas em linhas, um mês por coluna."""
    return grid.month_grid(db, person, day, months)


@router.post("/planning/grid/groups", status_code=201)
def create_grid_group(body: GridGroupIn, db: Session = Depends(get_session)):
    """Grupo novo no Mês a mês: seção própria (sem section) ou subgrupo de uma seção; keys = linhas que vão para ele."""
    g = grid.save_group(db, body.data())
    return commit(db, {"id": g.id, "name": g.name, "section": g.section, "flow": g.flow})


@router.put("/planning/grid/groups/{gid}")
def update_grid_group(gid: int, body: GridGroupIn, db: Session = Depends(get_session)):
    """Renomeia, muda de lugar e (com keys) troca as linhas do grupo."""
    g = grid.save_group(db, body.data(), grid.get_group(db, gid))
    return commit(db, {"id": g.id, "name": g.name, "section": g.section, "flow": g.flow})


@router.delete("/planning/grid/groups/{gid}")
def delete_grid_group(gid: int, db: Session = Depends(get_session)):
    """Apaga o grupo; as linhas voltam ao lugar automático."""
    return commit(db, {"returned": grid.delete_group(db, grid.get_group(db, gid))})


@router.put("/planning/grid/place")
def place_grid_row(body: GridPlaceIn, db: Session = Depends(get_session)):
    """Move uma linha para uma seção ou grupo (sem os dois: volta ao lugar automático)."""
    grid.place(db, body.key, body.section, body.group_id)
    return commit(db, {"ok": True})


# ---------------------------------------------------------------- relatórios
def _period(start: date | None, end: date | None, day: date, months: int) -> tuple[date, date]:
    end = dates.month_end(end or day)
    start = dates.month_start(start or dates.add_months(end, -(months - 1)))
    if start > end:
        raise Invalid("O início do período é depois do fim")
    return start, end


@router.get("/reports/insights")
def report_insights(period: str = "mes", date_: date | None = Query(None, alias="date"), person: str | None = None,
                    db: Session = Depends(get_session), day: date = Depends(today)):
    return insights.overview(db, person, period, date_ or day, day)


@router.get("/reports/summary")
def report_summary(start: date | None = None, end: date | None = None, by: str = "month", person: str | None = None,
                   db: Session = Depends(get_session), day: date = Depends(today)):
    s, e = _period(start, end, day, 12)
    return reports.summary(db, person, s, e, "year" if by == "year" else "month")


@router.get("/reports/categories")
def report_categories(start: date | None = None, end: date | None = None, kind: str = "despesa", person: str | None = None,
                      db: Session = Depends(get_session), day: date = Depends(today)):
    s, e = _period(start, end, day, 1)
    return reports.categories(db, person, s, e, "receita" if kind == "receita" else "despesa")


@router.get("/reports/balance")
def report_balance(months: int = Query(12, ge=2, le=60), person: str | None = None, db: Session = Depends(get_session),
                   day: date = Depends(today)):
    return reports.balance_history(db, person, months, day)


@router.get("/reports/projection")
def report_projection(months: int = Query(6, ge=1, le=24), person: str | None = None, db: Session = Depends(get_session),
                      day: date = Depends(today)):
    return reports.projection(db, person, months, day)
