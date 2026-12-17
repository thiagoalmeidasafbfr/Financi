"""Orçamento: limite mensal por categoria e acompanhamento do mês (o que já foi lançado na competência).

Limite na categoria principal vale para ela e as subcategorias; um limite sem mês vale para todos os meses,
e o de um mês específico substitui o padrão naquele mês."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid
from ..core.money import ZERO, D
from ..models import Budget, Category, Transaction
from . import scope


def limits(db: Session, month: date) -> dict[int, Decimal]:
    """Limite de cada categoria no mês (o específico do mês substitui o padrão)."""
    out: dict[int, Decimal] = {}
    rows = db.scalars(select(Budget).where(or_(Budget.month.is_(None), Budget.month == month))).all()
    for b in sorted(rows, key=lambda b: b.month is not None):
        out[b.category_id] = D(b.amount)
    return out


def spent_by_category(db: Session, start: date, end: date, account_ids: list[int] | None, kind: str = "despesa") -> dict[int | None, Decimal]:
    """Total lançado por categoria na competência (pago ou não). Despesa em positivo; estorno abate."""
    q = select(Transaction.category_id, func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.kind == kind, Transaction.date >= start, Transaction.date <= end).group_by(Transaction.category_id)
    if account_ids is not None:
        q = q.where(Transaction.account_id.in_(account_ids))
    sign = -1 if kind == "despesa" else 1
    return {cid: D(v) * sign for cid, v in db.execute(q).all()}


def remainders(db: Session, months: list[date], account_ids: list[int] | None = None) -> dict[date, Decimal]:
    """Quanto do orçamento de cada mês ainda não foi lançado (vai sair até o fim do mês, além do já previsto)."""
    out = {m: ZERO for m in months}
    if not months:
        return out
    budgets = db.scalars(select(Budget).where(or_(Budget.month.is_(None), Budget.month.in_(months)))).all()
    if not budgets:
        return out
    cats = scope.categories(db)
    q = select(Transaction.date, Transaction.category_id, func.sum(Transaction.amount)).where(
        Transaction.kind == "despesa", Transaction.date >= min(months), Transaction.date <= dates.month_end(max(months)),
    ).group_by(Transaction.date, Transaction.category_id)
    if account_ids is not None:
        q = q.where(Transaction.account_id.in_(account_ids))
    spent: dict[date, dict[int | None, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for d, cid, v in db.execute(q).all():
        spent[dates.month_start(d)][cid] -= D(v)
    for month in months:
        lim: dict[int, Decimal] = {}
        for b in sorted((b for b in budgets if b.month in (None, month)), key=lambda b: b.month is not None):
            lim[b.category_id] = D(b.amount)
        used_in = spent[month]
        for cid, amount in lim.items():
            c = cats.get(cid)
            if c is None or c.kind != "despesa" or (c.parent_id and c.parent_id in lim):
                continue  # a subcategoria já está dentro do limite da principal
            ids = scope.with_children(cats, cid) if not c.parent_id else [cid]
            used = sum((used_in.get(x, ZERO) for x in ids), ZERO)
            out[month] += max(amount - used, ZERO)
    return out


def month_view(db: Session, month: date, person, today: date) -> dict:
    month = dates.month_start(month)
    end = dates.month_end(month)
    ids = scope.account_ids(db, person)
    cats = scope.categories(db)
    lim = limits(db, month)
    spent = spent_by_category(db, month, end, ids)
    prev = spent_by_category(db, dates.add_months(month, -1), dates.month_end(dates.add_months(month, -1)), ids)
    income = sum(spent_by_category(db, month, end, ids, "receita").values(), ZERO)

    children: dict[int, list[Category]] = defaultdict(list)
    for c in cats.values():
        if c.parent_id:
            children[c.parent_id].append(c)
    rows = []
    for c in sorted((c for c in cats.values() if c.kind == "despesa" and not c.parent_id), key=lambda c: (c.sort_order, c.name)):
        kids = sorted(children.get(c.id, []), key=lambda k: (k.sort_order, k.name))
        kid_rows = [{"category_id": k.id, "name": k.name, "limit": lim.get(k.id), "spent": spent.get(k.id, ZERO),
                     "previous": prev.get(k.id, ZERO)} for k in kids]
        kid_rows = [r for r in kid_rows if r["limit"] or r["spent"] or (cats[r["category_id"]].active)]
        total_spent = spent.get(c.id, ZERO) + sum((r["spent"] for r in kid_rows), ZERO)
        kid_limits = [r["limit"] for r in kid_rows if r["limit"]]
        limit = lim.get(c.id) if c.id in lim else (sum(kid_limits, ZERO) if kid_limits else None)
        if not c.active and not limit and not total_spent:
            continue
        rows.append({
            "category_id": c.id, "name": c.name, "limit": limit, "own_limit": c.id in lim, "spent": total_spent,
            "previous": prev.get(c.id, ZERO) + sum((r["previous"] for r in kid_rows), ZERO),
            "remaining": (limit - total_spent) if limit is not None else None,
            "pct": float(total_spent / limit) if limit else None, "children": kid_rows,
        })
    rows.sort(key=lambda r: (r["limit"] is None, -(r["pct"] or 0), -r["spent"]))
    budgeted = [r for r in rows if r["limit"] is not None]
    total_limit = sum((r["limit"] for r in budgeted), ZERO)
    total_spent = sum((r["spent"] for r in rows), ZERO)
    return {
        "month": month, "rows": rows, "income": income,
        "totals": {"limit": total_limit, "spent_budgeted": sum((r["spent"] for r in budgeted), ZERO), "spent": total_spent,
                   "unbudgeted": sum((r["spent"] for r in rows if r["limit"] is None), ZERO),
                   "uncategorized": spent.get(None, ZERO), "free": income - total_limit,
                   "over": [r["name"] for r in budgeted if r["spent"] > r["limit"]]},
        "elapsed": (min(today, end) - month).days + 1 if today >= month else 0, "days": end.day,
    }


ALERT_AT = 0.75  # aviso calmo a partir de 75% do limite (acima de 100%: estourou)


def alerts(db: Session, month: date, person, today: date) -> list[dict]:
    """Categorias com limite que já usaram 75% ou mais no mês: quanto falta (ou passou) e quantos dias restam."""
    view = month_view(db, month, person, today)
    end = dates.month_end(view["month"])
    days_left = max((end - today).days + 1, 0) if view["month"] <= today <= end else None
    out = []
    for r in view["rows"]:
        if not r["limit"] or r["pct"] is None or r["pct"] < ALERT_AT:
            continue
        out.append({"category_id": r["category_id"], "name": r["name"], "spent": r["spent"], "limit": r["limit"],
                    "left": r["limit"] - r["spent"], "pct": r["pct"], "over": r["spent"] > r["limit"], "days_left": days_left})
    return sorted(out, key=lambda a: -a["pct"])


def set_limit(db: Session, category_id: int, amount, month: date | None) -> Budget | None:
    cat = db.get(Category, category_id)
    if cat is None:
        raise Invalid("Categoria não encontrada")
    if cat.kind != "despesa":
        raise Invalid("Orçamento é para categorias de despesa")
    month = dates.month_start(month) if month else None
    cond = Budget.month.is_(None) if month is None else Budget.month == month
    row = db.scalar(select(Budget).where(Budget.category_id == category_id, cond))
    value = D(amount) if amount not in (None, "") else ZERO
    if value < 0:
        raise Invalid("O limite não pode ser negativo")
    if value == 0:
        if row is not None:
            db.delete(row)
        db.flush()
        return None
    if row is None:
        row = Budget(category_id=category_id, month=month, amount=value)
        db.add(row)
    else:
        row.amount = value
    db.flush()
    return row


def suggest(db: Session, month: date, person, months_back: int = 3) -> list[dict]:
    """Média dos últimos meses (com lançamentos) por categoria principal, arredondada para dezena."""
    month = dates.month_start(month)
    start = dates.add_months(month, -months_back)
    ids = scope.account_ids(db, person)
    cats = scope.categories(db)
    q = select(func.min(Transaction.date)).where(Transaction.date >= start, Transaction.date < month)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    first = db.scalar(q)
    if first is None:
        return []
    n = max(1, min(months_back, dates.months_between(first, month)))
    spent = spent_by_category(db, start, dates.month_end(dates.add_months(month, -1)), ids)
    by_top: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for cid, v in spent.items():
        top = scope.top_level(cats, cid)
        if top is not None:
            by_top[top] += v
    out = []
    for cid, v in by_top.items():
        avg = v / n
        if avg > 1:
            out.append({"category_id": cid, "name": cats[cid].name, "amount": D(max(10, round(avg / 10) * 10))})
    return sorted(out, key=lambda r: -r["amount"])
