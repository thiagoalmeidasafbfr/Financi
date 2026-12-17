"""Perfil do app: como chamar você, quais avisos aparecem no sino e os primeiros passos.

Fica no banco (tabela fin_meta), então vale em todos os aparelhos. Não há dado sensível aqui.
"""
from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..models import Account, Budget, Goal, Meta, Transaction

KEY = "perfil"
# tipos de aviso que podem ser desligados (todos começam ligados)
NUDGES = {
    "orcamento": "Orçamento a partir de 75% do limite",
    "vencimentos": "Contas e faturas que vencem hoje ou amanhã",
    "atrasos": "Lançamentos e faturas atrasados",
    "metas": "Metas atingidas ou com prazo vencido",
    "poupanca": "Quando sobra mais que no mês anterior",
    "fim_de_semana": "Fim de semana acima do normal",
    "fechamento": "Fechamento do mês (últimos e primeiros dias)",
    "revisar": "Importados para revisar",
}


def _load(db: Session) -> dict:
    row = db.get(Meta, KEY)
    try:
        return json.loads(row.value) if row else {}
    except ValueError:
        return {}


def steps(db: Session) -> dict[str, bool]:
    """Primeiros passos: o que já existe no app."""
    has = lambda model: bool(db.scalar(select(func.count()).select_from(model)))  # noqa: E731
    return {"conta": has(Account), "lancamento": has(Transaction), "orcamento": bool(db.scalar(
        select(func.count()).select_from(Budget).where(Budget.amount > 0))), "meta": has(Goal)}


def get(db: Session) -> dict:
    raw = _load(db)
    nudges = raw.get("avisos") or {}
    return {
        "name": raw.get("name") or None,
        "avisos": {k: bool(nudges.get(k, True)) for k in NUDGES},
        "avisos_nomes": NUDGES,
        "ocultar_primeiros_passos": bool(raw.get("ocultar_primeiros_passos")),
        "passos": steps(db),
    }


def update(db: Session, data: dict) -> dict:
    raw = _load(db)
    if "name" in data:
        name = (data["name"] or "").strip()
        if len(name) > 40:
            raise Invalid("Use até 40 letras no nome")
        raw["name"] = name or None
    if "avisos" in data:
        unknown = set(data["avisos"] or {}) - set(NUDGES)
        if unknown:
            raise Invalid(f"Aviso desconhecido: {', '.join(sorted(unknown))}")
        raw["avisos"] = {**(raw.get("avisos") or {}), **{k: bool(v) for k, v in (data["avisos"] or {}).items()}}
    if "ocultar_primeiros_passos" in data:
        raw["ocultar_primeiros_passos"] = bool(data["ocultar_primeiros_passos"])
    row = db.get(Meta, KEY)
    if row is None:
        db.add(Meta(key=KEY, value=json.dumps(raw)))
    else:
        row.value = json.dumps(raw)
    db.flush()
    return get(db)


def enabled(db: Session) -> dict[str, bool]:
    return get(db)["avisos"]
