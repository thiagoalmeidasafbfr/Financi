"""Recibo por foto: a IA lê valor, data, estabelecimento e categoria; o formulário de lançamento abre preenchido
para a pessoa conferir e salvar (nada é gravado sem ela)."""
from __future__ import annotations

import base64
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..integrations import ai
from ..models import Category
from . import categorize


def read(db: Session, content: bytes, media_type: str, today: date, client=None) -> dict:
    if client is None and not ai.available():
        raise Invalid("Ler recibos precisa da chave ANTHROPIC_API_KEY no servidor")
    if media_type not in ai.IMAGE_TYPES:
        raise Invalid("Envie uma foto em JPG, PNG ou WEBP")
    labels = categorize._labels(list(db.scalars(select(Category).where(Category.active.is_(True)))))
    got = ai.read_receipt(base64.standard_b64encode(content).decode(), media_type, list(labels), today.isoformat(),
                          client=client)
    if not got.get("is_receipt"):
        raise Invalid("Não parece um recibo ou comprovante. Tente outra foto ou lance à mão.")
    kind = "receita" if got.get("kind") == "receita" else "despesa"
    cat = labels.get(got.get("category") or "")
    try:
        when = date.fromisoformat(got.get("date") or "")
        when = when if when.year >= 2000 and when <= today else today  # data ilegível ou no futuro: hoje
    except ValueError:
        when = today
    amount = round(abs(float(got.get("amount") or 0)), 2)
    return {"kind": kind, "amount": amount or None, "date": when, "description": (got.get("description") or "").strip()[:120],
            "category_id": cat.id if cat is not None and cat.kind == kind else None}
