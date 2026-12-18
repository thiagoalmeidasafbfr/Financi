"""Empréstimos: valor recebido e data do crédito, para calcular o custo efetivo (taxa implícita) e o custo total.

Revisão: 0004_loan_principal (anterior: 0003_grid_groups)
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_loan_principal"
down_revision = "0003_grid_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("fin_loans") as b:
        b.add_column(sa.Column("principal", sa.Numeric(14, 2)))
        b.add_column(sa.Column("contracted_on", sa.Date))


def downgrade() -> None:
    with op.batch_alter_table("fin_loans") as b:
        b.drop_column("contracted_on")
        b.drop_column("principal")
