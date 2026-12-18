"""Grupos do Mês a mês: seções novas e subgrupos criados pela pessoa, e para onde cada linha foi movida.

Revisão: 0003_grid_groups (anterior: 0002_ledger)
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_grid_groups"
down_revision = "0002_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fin_grid_groups",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("section", sa.String(20)),
        sa.Column("flow", sa.String(10), nullable=False, server_default="saida"),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "fin_grid_placements",
        sa.Column("row_key", sa.String(300), primary_key=True),
        sa.Column("section", sa.String(20)),
        sa.Column("group_id", sa.Integer, sa.ForeignKey("fin_grid_groups.id", ondelete="CASCADE")),
    )
    op.create_index("ix_fin_grid_placements_group_id", "fin_grid_placements", ["group_id"])


def downgrade() -> None:
    op.drop_index("ix_fin_grid_placements_group_id", table_name="fin_grid_placements")
    op.drop_table("fin_grid_placements")
    op.drop_table("fin_grid_groups")
