"""Compromissos: quanto da renda de cada mês já está comprometido com contas fixas, parcelas e contas agendadas,
e quando cada parcela termina (o alívio no orçamento)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..models import Series, Transaction
from . import scope

TYPES = ("fixas", "parcelas", "avulsas")
RELIEF_MONTHS = 24


def commitments(db: Session, person, today: date, months: int = 12) -> dict:
    months = max(3, min(months, 24))
    ids = scope.account_ids(db, person)
    m0 = dates.month_start(today)
    last = dates.month_end(dates.add_months(m0, months - 1))
    series_info = {s.id: s for s in db.scalars(select(Series))}

    q = select(Transaction.date, Transaction.kind, Transaction.amount, Transaction.series_id, Transaction.paid_at,
               Transaction.description).where(Transaction.kind != "transferencia", Transaction.date >= m0,
                                              Transaction.date <= last)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))

    zero = lambda: [ZERO] * months  # noqa: E731
    income = zero()
    totals = {k: zero() for k in TYPES}
    items: dict[tuple[str, str], list[Decimal]] = defaultdict(zero)
    labels: dict[tuple[str, str], str] = {}
    for d, kind, amount, sid, paid_at, desc in db.execute(q):
        i = dates.months_between(m0, d)
        v = D(amount)
        if kind == "receita":
            income[i] += v
            continue
        s = series_info.get(sid)
        if s is not None:
            t = "fixas" if s.kind == "recorrente" else "parcelas"
            key = (t, f"s{sid}")
            labels[key] = s.description
        elif paid_at is None:
            t, key = "avulsas", ("avulsas", desc.upper())
            labels[key] = desc
        else:
            continue  # gasto do dia a dia já feito: não é compromisso
        totals[t][i] -= v
        items[key][i] -= v

    rows = []
    for i in range(months):
        committed = sum((totals[t][i] for t in TYPES), ZERO)
        rows.append({"month": dates.add_months(m0, i), "renda": income[i], **{t: totals[t][i] for t in TYPES},
                     "comprometido": committed, "livre": income[i] - committed,
                     "pct": float(committed / income[i]) if income[i] > 0 else None})
    detail = {t: sorted(({"label": labels[k], "values": v} for k, v in items.items() if k[0] == t),
                        key=lambda x: -sum(x["values"], ZERO)) for t in TYPES}
    return {"months": rows, "detail": detail, "reliefs": reliefs(db, ids, today, series_info)}


def reliefs(db: Session, ids: list[int] | None, today: date, series_info: dict[int, Series]) -> list[dict]:
    """Parcelas e contas com fim que terminam nos próximos meses: quanto sai do orçamento e a partir de quando."""
    horizon = dates.month_end(dates.add_months(today, RELIEF_MONTHS))
    q = select(Transaction.series_id, func.max(Transaction.date), func.count()).where(
        Transaction.series_id.is_not(None), Transaction.kind == "despesa").group_by(Transaction.series_id)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    out = []
    for sid, last, _n in db.execute(q):
        s = series_info.get(sid)
        if s is None or (s.kind == "recorrente" and s.end_date is None and s.count is None) or last < today or last > horizon:
            continue
        out.append({"series_id": sid, "label": s.description, "kind": s.kind, "amount": D(s.amount), "last": last,
                    "from_month": dates.add_months(last, 1)})
    out.sort(key=lambda r: (r["from_month"], -r["amount"]))
    return out
