"""Esquema da versão anterior garantido (ponto de partida de qualquer banco).

Revisão: 0001_legacy (anterior: nenhuma)
"""
from alembic import op

from app.migrations import legacy

revision = "0001_legacy"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    legacy.ensure(op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("Para voltar, restaure o backup (branch do Neon) feito antes da migração.")
