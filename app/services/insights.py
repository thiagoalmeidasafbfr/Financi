"""Visão geral (semana, mês ou ano) e insights em linguagem simples, calculados dos lançamentos — sem IA.

Mesmas definições dos relatórios: receitas e despesas pela competência (data), pagas ou não, sem transferências e
sem pagamento de fatura. Cada insight é uma frase curta com o número que a sustenta e um caminho para agir.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..models import Series, Transaction
from . import budgets, scope

PERIODS = ("semana", "mes", "ano")
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]
TREND = {"semana": 8, "mes": 6, "ano": 5}  # quantos períodos nas barrinhas e no gráfico
PER_MONTH = {"mensal": Decimal(1), "semanal": Decimal(52) / 12, "anual": Decimal(1) / 12}


def bounds(period: str, ref: date) -> tuple[date, date]:
    if period == "semana":
        start = ref - timedelta(days=ref.weekday())  # segunda-feira
        return start, start + timedelta(days=6)
    if period == "ano":
        return date(ref.year, 1, 1), date(ref.year, 12, 31)
    return dates.month_start(ref), dates.month_end(ref)


def shift(period: str, start: date, n: int) -> date:
    if period == "semana":
        return start + timedelta(weeks=n)
    if period == "ano":
        return date(start.year + n, 1, 1)
    return dates.add_months(start, n)


def label(period: str, start: date, end: date) -> str:
    if period == "semana":
        if start.month == end.month:
            return f"{start.day} a {end.day} de {MONTHS[end.month - 1]}"
        return f"{start.day} de {MONTHS[start.month - 1][:3]} a {end.day} de {MONTHS[end.month - 1][:3]}"
    if period == "ano":
        return str(start.year)
    return f"{MONTHS[start.month - 1]} de {start.year}"


def _prev_name(period: str, start: date, partial: bool) -> str:
    """Com que período a frase compara ("em outubro", "na semana anterior", "até o mesmo dia de outubro")."""
    if period == "semana":
        return "no mesmo ponto da semana anterior" if partial else "na semana anterior"
    prev = str(start.year - 1) if period == "ano" else MONTHS[dates.add_months(start, -1).month - 1]
    return f"até a mesma data de {prev}" if partial else f"em {prev}"


def _money(v: Decimal) -> str:
    q = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {q}"


def _share(p: float) -> str:
    """Fração em palavras quando é redonda o bastante ("cerca de um terço")."""
    for value, words in ((0.5, "metade"), (1 / 3, "um terço"), (0.25, "um quarto"), (0.2, "um quinto")):
        if abs(p - value) <= 0.03:
            return f"cerca de {words}"
    return f"{round(p * 100)}%"


def _totals(db: Session, start: date, end: date, ids) -> tuple[Decimal, Decimal]:
    q = select(Transaction.kind, func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.kind != "transferencia", Transaction.date >= start, Transaction.date <= end).group_by(Transaction.kind)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    got = {k: D(v) for k, v in db.execute(q)}
    return got.get("receita", ZERO), -got.get("despesa", ZERO)


def _by_top(db: Session, start: date, end: date, ids) -> tuple[dict, dict]:
    """Despesas por categoria principal e, dentro de cada uma, por subcategoria."""
    cats = scope.categories(db)
    tops: dict[int | None, Decimal] = defaultdict(lambda: ZERO)
    kids: dict[int | None, dict[int, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for cid, v in budgets.spent_by_category(db, start, end, ids).items():
        top = scope.top_level(cats, cid)
        tops[top] += v
        if cid is not None and cid != top:
            kids[top][cid] += v
    return tops, kids


def overview(db: Session, person, period: str, ref: date, today: date) -> dict:
    period = period if period in PERIODS else "mes"
    ids = scope.account_ids(db, person)
    cats = scope.categories(db)
    name = lambda cid: cats[cid].name if cid in cats else "Sem categoria"  # noqa: E731
    start, end = bounds(period, ref)
    pstart, pend = bounds(period, shift(period, start, -1))
    current = start <= today <= end
    # período em andamento: compara com o anterior até o mesmo ponto (metade do mês contra metade do mês)
    cmp_end = min(pend, pstart + (today - start)) if current else pend
    partial = cmp_end < pend
    # o que entra na comparação: até hoje no período atual (o resto do mês ainda pode ter lançamentos agendados)
    ccut = min(end, today) if partial else end
    rec, desp = _totals(db, start, end, ids)
    crec, cdesp = _totals(db, start, ccut, ids) if partial else (rec, desp)
    prec, pdesp = _totals(db, pstart, cmp_end, ids)

    # tendência: os últimos períodos do mesmo tipo (barrinhas e receitas × despesas)
    trend = []
    for k in range(TREND[period] - 1, -1, -1):
        s, e = bounds(period, shift(period, start, -k))
        r, d = _totals(db, s, e, ids)
        trend.append({"start": s, "end": e, "receitas": r, "despesas": d})

    # gasto por dia (semana e mês) e média por dia até hoje
    days_elapsed = (min(end, today) - start).days + 1 if today >= start else 0
    q = select(Transaction.date, func.sum(Transaction.amount)).where(
        Transaction.kind == "despesa", Transaction.date >= start, Transaction.date <= end).group_by(Transaction.date)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    per_day = {d: -D(v) for d, v in db.execute(q)}
    daily = []
    if period != "ano":
        d = start
        while d <= end:
            daily.append({"date": d, "despesas": per_day.get(d, ZERO)})
            d += timedelta(days=1)
    spent_so_far = sum((v for d, v in per_day.items() if d <= today), ZERO)
    media_dia = D(spent_so_far / days_elapsed) if days_elapsed else None
    weekend = sum((v for d, v in per_day.items() if d.weekday() >= 5 and v > 0), ZERO)
    positive = sum((v for v in per_day.values() if v > 0), ZERO)

    tops, _ = _by_top(db, start, end, ids)
    ctops, ckids = _by_top(db, start, ccut, ids) if partial else (tops, _)
    ptops, pkids = _by_top(db, pstart, cmp_end, ids)
    total = sum((v for v in tops.values() if v > 0), ZERO)
    categories = sorted(({"category_id": c, "name": name(c), "total": v, "to_date": ctops.get(c, ZERO),
                          "previous": ptops.get(c, ZERO), "pct": float(v / total) if total > 0 else 0.0}
                         for c, v in tops.items() if v > 0), key=lambda r: -r["total"])

    # recorrentes ativas (despesa), em valor por mês
    recurring = []
    for s in db.scalars(select(Series).where(Series.kind == "recorrente", Series.tx_kind == "despesa")):
        if ids is not None and s.account_id not in ids:
            continue
        if s.end_date is not None and s.end_date < today:
            continue
        nxt = db.scalar(select(func.min(Transaction.date)).where(Transaction.series_id == s.id, Transaction.date >= today))
        if nxt is None:
            continue
        recurring.append({"series_id": s.id, "description": s.description, "amount": D(s.amount), "frequency": s.frequency,
                          "per_month": D(D(s.amount) * PER_MONTH.get(s.frequency, Decimal(1))), "next_date": nxt,
                          "category": name(scope.top_level(cats, s.category_id)) if s.category_id else "Sem categoria"})
    recurring.sort(key=lambda r: -r["per_month"])
    recurring_month = sum((r["per_month"] for r in recurring), ZERO)

    # maiores gastos do período
    q = select(Transaction).where(Transaction.kind == "despesa", Transaction.amount < 0, Transaction.date >= start,
                                  Transaction.date <= end).order_by(Transaction.amount, Transaction.date).limit(5)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    largest = [{"id": t.id, "description": t.description, "date": t.date, "amount": -D(t.amount),
                "category": name(scope.top_level(cats, t.category_id)) if t.category_id else "Sem categoria"}
               for t in db.scalars(q)]

    compare = [{"category_id": c, "name": name(c), "total": ctops.get(c, ZERO), "previous": ptops.get(c, ZERO)}
               for c in set(ctops) | set(ptops)]
    insights = _insights(period, start, end, current, partial, rec, desp, categories, compare, ckids, pkids, name,
                         weekend, positive, recurring_month, largest)
    return {
        "period": period, "start": start, "end": end, "label": label(period, start, end),
        "previous": {"start": pstart, "end": cmp_end, "label": label(period, pstart, pend), "receitas": prec, "despesas": pdesp,
                     "partial": partial},
        "to_date": {"end": ccut, "receitas": crec, "despesas": cdesp},
        "current": current, "today": today,
        "receitas": rec, "despesas": desp, "resultado": rec - desp,
        "poupanca": float((rec - desp) / rec) if rec > 0 else None,
        "media_dia": media_dia, "dias": days_elapsed,
        "trend": trend, "daily": daily, "categories": categories,
        "recurring": recurring, "recurring_month": recurring_month, "largest": largest, "insights": insights,
    }


def _insights(period, start, end, current, partial, rec, desp, categories, compare, kids, pkids, name, weekend, positive,
              recurring_month, largest) -> list[dict]:
    out: list[dict] = []
    week = "nesta semana" if current else f"na semana de {label(period, start, end)}"
    when = {"semana": week, "mes": f"em {MONTHS[start.month - 1]}", "ano": f"em {start.year}"}[period]
    before = _prev_name(period, start, partial)

    # o que mais mudou (subiu ou caiu) contra o período anterior
    changes = []
    for r in compare:
        prev, now = r["previous"], r["total"]
        if prev > 0 and abs(now - prev) >= 50 and abs(now - prev) / prev >= Decimal("0.1"):
            changes.append((now - prev, r))
    up = max((c for c in changes if c[0] > 0), key=lambda c: c[0], default=None)
    if up:
        delta, r = up
        pct = round(delta / r["previous"] * 100)
        child = _main_child(kids.get(r["category_id"], {}), pkids.get(r["category_id"], {}), name)
        is_top = bool(categories) and categories[0]["category_id"] == r["category_id"]
        out.append({"kind": "subiu", "tone": "warn", "category_id": r["category_id"],
                    "title": f"{r['name']} subiu {pct}% {when}",
                    "text": f"{_money(r['total'])}{' até hoje' if partial else ''}, {_money(delta)} a mais que {before}."
                            + (f" A maior parte veio de {child}." if child else "")
                            + (f" É a maior categoria: {_share(categories[0]['pct'])} dos gastos." if is_top else "")})
    if desp > 0 and categories and not (up and up[1]["category_id"] == categories[0]["category_id"]):
        top = categories[0]
        out.append({"kind": "maior", "tone": "accent", "category_id": top["category_id"],
                    "title": f"{top['name']} foi a maior categoria {when}",
                    "text": f"{_money(top['total'])}, {_share(top['pct'])} de tudo o que você gastou."})
    down = max((c for c in changes if c[0] < 0), key=lambda c: -c[0], default=None)
    if down:
        delta, r = down
        pct = round(-delta / r["previous"] * 100)
        out.append({"kind": "caiu", "tone": "pos", "category_id": r["category_id"],
                    "title": f"{r['name']} caiu {pct}% {when}",
                    "text": f"{_money(-delta)} a menos que {before}. Bom sinal."})
    if rec > 0 and period != "semana":  # renda costuma cair uma vez por mês: na semana a taxa engana
        rate = (rec - desp) / rec
        if rate >= 0:
            out.append({"kind": "poupanca", "tone": "pos", "title": f"Sobrou {round(rate * 100)}% do que entrou",
                        "text": f"{_money(rec - desp)} de {_money(rec)}."
                                + (" Uma boa referência é guardar pelo menos 10% a 20%." if rate < Decimal("0.1") else "")})
        else:
            out.append({"kind": "poupanca", "tone": "warn", "title": "Saiu mais do que entrou",
                        "text": f"{_money(desp - rec)} além das receitas {when}."})
    if positive > 0 and period != "ano" and weekend / positive >= Decimal("0.45") and positive >= 200:
        out.append({"kind": "fim_de_semana", "tone": "accent",
                    "title": f"{round(weekend / positive * 100)}% dos gastos foram no fim de semana",
                    "text": f"{_money(weekend)} em sábados e domingos. Combinar um valor para o fim de semana ajuda."})
    if recurring_month > 0 and period == "mes" and current and rec > 0:
        out.append({"kind": "recorrentes", "tone": "accent",
                    "title": f"Contas fixas levam {round(recurring_month / rec * 100)}% da renda",
                    "text": f"{_money(recurring_month)} por mês em recorrências. Revise as que não usa mais."})
    if largest:
        t = largest[0]
        out.append({"kind": "maior_gasto", "tone": "", "title": f"O maior gasto foi {t['description']}",
                    "text": f"{_money(t['amount'])} em {t['date'].day:02d}/{t['date'].month:02d}, em {t['category']}."})
    if not out and not compare and rec == 0 and desp == 0:
        out.append({"kind": "vazio", "tone": "", "title": "Ainda sem movimento neste período",
                    "text": "Lance ou importe seus gastos: os insights aparecem aqui."})
    return out


def _main_child(now: dict, before: dict, name) -> str | None:
    """A subcategoria que mais cresceu (quando explica a maior parte da alta)."""
    best = max(now, key=lambda c: now[c] - before.get(c, ZERO), default=None)
    if best is None or now[best] - before.get(best, ZERO) <= 0:
        return None
    return name(best)
