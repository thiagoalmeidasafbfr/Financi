"""Dependências comuns das rotas: sessão do banco, "hoje" e a atualização diária das recorrências."""
from __future__ import annotations

from datetime import date

from fastapi import Depends
from sqlalchemy.orm import Session

from ..core import dates
from ..db import get_session
from ..services import series


def today() -> date:
    return dates.today()


def fresh(db: Session = Depends(get_session)) -> None:
    """Antes de mostrar dados: estende as recorrências e efetiva no cartão o que chegou na data (uma vez por dia)."""
    series.refresh(db)


def commit(db: Session, value=None):
    db.commit()
    return value
