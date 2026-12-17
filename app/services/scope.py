"""Filtro por pessoa (de quem é a conta) e consultas de apoio usadas por vários serviços."""
from __future__ import annotations

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..models import LIQUID_KINDS, Account, Category

ALL, JOINT = "all", "conjunto"
_CACHE = "scope_cache"


def _memo(db: Session, key, load):
    """Contas e categorias são lidas por vários serviços na mesma requisição: lê uma vez por sessão.
    Qualquer gravação (flush/commit/rollback) descarta o que foi guardado."""
    cache = db.info.setdefault(_CACHE, {})
    if key not in cache:
        cache[key] = load()
    return cache[key]


@event.listens_for(Session, "after_flush")
@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_soft_rollback")
def _forget(session, *_):
    session.info.pop(_CACHE, None)


def normalize(person) -> str | int:
    """None/'all' = todas as contas, 'conjunto' = sem titular, número = da pessoa."""
    if person in (None, "", ALL):
        return ALL
    if person == JOINT:
        return JOINT
    try:
        return int(person)
    except (TypeError, ValueError):
        raise Invalid("Filtro de pessoa inválido") from None


def accounts(db: Session, person=None, active_only: bool = True) -> list[Account]:
    person = normalize(person)

    def load():
        q = select(Account).order_by(Account.kind == "cartao", Account.name)
        if active_only:
            q = q.where(Account.active.is_(True))
        if person == JOINT:
            q = q.where(Account.owner_id.is_(None))
        elif person != ALL:
            q = q.where(Account.owner_id == person)
        return list(db.scalars(q))

    return list(_memo(db, ("accounts", person, active_only), load))


def account_ids(db: Session, person=None, active_only: bool = False) -> list[int] | None:
    """Ids das contas da pessoa; None quando não há filtro (todas)."""
    if normalize(person) == ALL:
        return None
    return [a.id for a in accounts(db, person, active_only=active_only)]


def liquid(accs: list[Account]) -> list[Account]:
    return [a for a in accs if a.kind in LIQUID_KINDS]


def categories(db: Session) -> dict[int, Category]:
    return dict(_memo(db, "categories", lambda: {c.id: c for c in db.scalars(select(Category))}))


def with_children(cats: dict[int, Category], category_id: int) -> set[int]:
    """A categoria e as subcategorias (um nível)."""
    return {category_id, *(c.id for c in cats.values() if c.parent_id == category_id)}


def top_level(cats: dict[int, Category], category_id: int | None) -> int | None:
    c = cats.get(category_id) if category_id is not None else None
    return c.parent_id or c.id if c else None
