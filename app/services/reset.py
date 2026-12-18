"""Apagar a base inteira: volta o Financi ao estado de instalação nova.

Sai tudo o que é dado financeiro e cadastro: lançamentos, contas e cartões, faturas, recorrências, parcelamentos,
empréstimos, orçamentos, metas, importações, pessoas, categorias e regras (as categorias e regras de partida
voltam) e os grupos do Mês a mês. Ficam o acesso (Face ID/digital cadastrados) e a cópia da versão anterior guardada na atualização
(tabelas fin_legacy_*, que o app não lê).
"""
from __future__ import annotations

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..models import (
    Account,
    Budget,
    Category,
    Goal,
    GoalContribution,
    GridGroup,
    GridPlacement,
    ImportBatch,
    Invoice,
    Loan,
    Meta,
    Person,
    Rule,
    Series,
    Transaction,
)
from ..seed import seed
from . import series

CONFIRMATION = "APAGAR"
# ordem: quem aponta para outra tabela sai antes dela
TABLES = (GridPlacement, GridGroup, GoalContribution, Goal, Budget, Rule, Transaction, Loan, Series, Invoice, ImportBatch,
          Account, Category, Person)


def counts(db: Session) -> dict[str, int]:
    """O que existe hoje (para a tela mostrar o que vai sair)."""
    n = lambda model: db.scalar(select(func.count()).select_from(model)) or 0  # noqa: E731
    return {"lancamentos": n(Transaction), "contas": n(Account), "recorrencias": n(Series), "orcamentos": n(Budget),
            "metas": n(Goal), "importacoes": n(ImportBatch), "pessoas": n(Person), "regras": n(Rule)}


def wipe(db: Session, confirmation: str) -> dict[str, int]:
    if (confirmation or "").strip().upper() != CONFIRMATION:
        raise Invalid(f"Para apagar, digite {CONFIRMATION}")
    before = counts(db)
    # referências da tabela para ela mesma: soltas antes de apagar
    db.execute(update(Account).values(payment_account_id=None))
    db.execute(update(Category).values(parent_id=None))
    for model in TABLES:
        db.execute(delete(model))
    # o relatório da atualização não vale mais; o perfil (nome e avisos) também sai
    db.execute(delete(Meta).where(Meta.key.in_(["migracao_v2", "perfil"])))
    db.flush()
    seed(db)
    series.reset_refresh()
    return before
