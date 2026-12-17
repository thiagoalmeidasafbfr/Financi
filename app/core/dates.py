"""Datas: "hoje" no fuso de São Paulo (o servidor roda em UTC) e contas com meses."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")
_frozen: date | None = None


def today() -> date:
    return _frozen or datetime.now(TZ).date()


def freeze(d: date | None) -> None:
    """Fixa o "hoje" (testes). None volta ao relógio."""
    global _frozen
    _frozen = d


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    """Primeiro dia do mês n meses depois de d."""
    i = d.year * 12 + d.month - 1 + n
    return date(i // 12, i % 12 + 1, 1)


def months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def day_in_month(m: date, day: int) -> date:
    """O dia `day` no mês de m; no mês mais curto, o último dia (31 → 30/28)."""
    return date(m.year, m.month, min(day, calendar.monthrange(m.year, m.month)[1]))


def shift_months(d: date, n: int, day: int | None = None) -> date:
    """A mesma data n meses depois, mantendo o dia (ou `day`) quando o mês permite."""
    return day_in_month(add_months(d, n), day or d.day)


def step(d: date, frequency: str, k: int, day: int | None = None) -> date:
    """k-ésima repetição a partir de d."""
    if frequency == "semanal":
        return d + timedelta(weeks=k)
    if frequency == "anual":
        return shift_months(d, 12 * k, day)
    return shift_months(d, k, day)
