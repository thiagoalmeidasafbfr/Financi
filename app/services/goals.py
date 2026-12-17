"""Metas: valor-alvo com prazo opcional. O progresso é o saldo da conta ligada (ex.: poupança da viagem)
ou a soma dos aportes registrados na própria meta."""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..core import dates
from ..core.errors import Invalid, NotFound
from ..core.money import ZERO, D
from ..models import Account, Goal, GoalContribution, Transaction
from . import ledger, reports


def get(db: Session, gid: int) -> Goal:
    g = db.get(Goal, gid)
    if g is None:
        raise NotFound("Meta não encontrada")
    return g


def overview(db: Session, today: date) -> list[dict]:
    goals = list(db.scalars(select(Goal).options(selectinload(Goal.contributions)).order_by(Goal.active.desc(), Goal.target_date, Goal.id)))
    accounts = {a.id: a for a in db.scalars(select(Account))}
    bal = ledger.balances(db, [accounts[g.account_id] for g in goals if g.account_id in accounts])
    out = []
    for g in goals:
        progress = bal.get(g.account_id, ZERO) if g.account_id else sum((D(c.amount) for c in g.contributions), ZERO)
        target = D(g.target)
        missing = max(target - progress, ZERO)
        months = None
        if g.target_date and g.target_date >= today:
            months = max(1, round((g.target_date - today).days / 30.44))  # meses inteiros até o prazo
        out.append({
            "id": g.id, "name": g.name, "target": target, "target_date": g.target_date, "account_id": g.account_id,
            "account": accounts[g.account_id].name if g.account_id in accounts else None, "notes": g.notes, "active": g.active,
            "progress": progress, "missing": missing, "pct": float(min(progress / target, 1)) if target > 0 else None,
            "months_left": months, "monthly_needed": D(missing / months) if months and missing > 0 else None,
            "late": bool(g.target_date and g.target_date < today and missing > 0),
            "contributions": [{"id": c.id, "date": c.date, "amount": D(c.amount), "notes": c.notes}
                              for c in sorted(g.contributions, key=lambda c: c.date, reverse=True)],
        })
    return out


def capacity(db: Session, today: date, months: int = 3) -> dict:
    """Quanto sobra por mês, em média (receitas − despesas dos últimos meses fechados com movimento):
    a base para sugerir o plano de uma meta."""
    m0 = dates.month_start(today)
    start = dates.add_months(m0, -months)
    flows = reports.flows(db, start, dates.month_end(dates.add_months(m0, -1)), None)
    used = [v for v in flows.values() if v["receitas"] or v["despesas"]]
    if not used:
        return {"media_sobra": None, "meses": 0}
    left = sum((v["receitas"] - v["despesas"] for v in used), ZERO) / len(used)
    return {"media_sobra": D(left).quantize(D("0.01")), "meses": len(used)}


def save(db: Session, data: dict, goal: Goal | None = None) -> Goal:
    goal = goal or Goal()
    if "name" in data or goal.id is None:
        name = (data.get("name") or "").strip()
        if not name:
            raise Invalid("Dê um nome à meta")
        goal.name = name[:120]
    if "target" in data or goal.id is None:
        target = D(data.get("target"))
        if target <= 0:
            raise Invalid("Informe o valor da meta")
        goal.target = target
    if "target_date" in data:
        goal.target_date = data["target_date"]
    if "account_id" in data:
        if data["account_id"] is not None and db.get(Account, data["account_id"]) is None:
            raise Invalid("Conta não encontrada")
        goal.account_id = data["account_id"]
    if "notes" in data:
        goal.notes = (data["notes"] or "").strip() or None
    if "active" in data:
        goal.active = bool(data["active"])
    db.add(goal)
    db.flush()
    return goal


def contribute(db: Session, goal: Goal, data: dict, today: date) -> GoalContribution:
    if goal.account_id:
        raise Invalid("Esta meta acompanha o saldo da conta: o progresso vem dela")
    amount = D(data.get("amount"))
    if amount == 0:
        raise Invalid("Informe o valor do aporte (negativo para retirada)")
    c = GoalContribution(goal_id=goal.id, date=data.get("date") or today, amount=amount,
                         notes=(data.get("notes") or "").strip()[:255] or None)
    db.add(c)
    db.flush()
    return c


def delete_contribution(db: Session, goal: Goal, cid: int) -> None:
    c = db.get(GoalContribution, cid)
    if c is None or c.goal_id != goal.id:
        raise NotFound("Aporte não encontrado")
    db.delete(c)
    db.flush()


def history(db: Session, goal: Goal, today: date, months: int = 12) -> dict:
    """Evolução do guardado (fim de cada mês, o mês atual até hoje) e o ritmo dos últimos 3 meses, com a data em
    que a meta é atingida se o ritmo continuar."""
    acc = db.get(Account, goal.account_id) if goal.account_id else None

    def at(day: date) -> D:
        if goal.account_id:
            if acc is None:
                return ZERO
            moved = db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.account_id == acc.id, Transaction.paid_at.is_not(None), Transaction.paid_at <= day))
            return D(acc.opening_balance) + D(moved)
        return D(db.scalar(select(func.coalesce(func.sum(GoalContribution.amount), 0)).where(
            GoalContribution.goal_id == goal.id, GoalContribution.date <= day)))

    m0 = dates.month_start(today)
    # desde o primeiro movimento: o primeiro aporte, ou o primeiro lançamento da conta acompanhada
    if acc is not None:
        moved = db.scalar(select(func.min(Transaction.date)).where(Transaction.account_id == acc.id))
    else:
        moved = min((c.date for c in goal.contributions), default=None)
    first = dates.month_start(moved) if moved else dates.month_start(goal.created_at.date()) if goal.created_at else m0
    start = max(min(first, m0), dates.add_months(m0, -(months - 1)))
    points = []
    m = start
    while m <= m0:
        points.append({"month": m, "value": at(min(dates.month_end(m), today))})
        m = dates.add_months(m, 1)
    now = at(today)
    pace = ((now - at(dates.shift_months(today, -3))) / 3).quantize(D("0.01"))
    missing = max(D(goal.target) - now, ZERO)
    eta = eta_months = None
    if missing > 0 and pace > 0:
        eta_months = math.ceil(missing / pace)
        eta = dates.add_months(m0, eta_months) if eta_months <= 600 else None
    return {"points": points, "pace": pace, "eta": eta, "eta_months": eta_months if eta else None}
