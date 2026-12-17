"""Livro-caixa único: lançamentos pagos/pendentes, faturas, séries, empréstimos e metas; converte os dados antigos.

Revisão: 0002_ledger (anterior: 0001_legacy)

Ordem: (A) tabelas e colunas novas; (B) conversão dos dados (app/migrations/convert_v2.py), com as colunas antigas
ainda presentes; (C) remoção do que ficou obsoleto e as tabelas antigas renomeadas para fin_legacy_* (ou apagadas,
se vazias); (D) categorias de partida num banco novo e o relatório de conferência em fin_meta.
Tudo numa transação: se a conferência dos saldos falhar, nada muda.
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.orm import Session

from app.migrations import convert_v2, legacy

revision = "0002_ledger"
down_revision = "0001_legacy"
branch_labels = None
depends_on = None

Money = sa.Numeric(14, 2)


def upgrade() -> None:
    bind = op.get_bind()
    _add_schema()
    report = convert_v2.convert(bind)
    _finish_schema(bind)
    _seed_if_new(bind)
    _save_report(bind, report)


def downgrade() -> None:
    raise NotImplementedError("Para voltar, restaure o backup (branch do Neon) feito antes da migração.")


def _add_schema() -> None:
    op.create_table(
        "fin_invoices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("fin_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("month", sa.Date, nullable=False),
        sa.Column("closing_date", sa.Date, nullable=False),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.UniqueConstraint("account_id", "month", name="uq_invoice_month"),
    )
    op.create_index("ix_fin_invoices_account_id", "fin_invoices", ["account_id"])
    op.create_table(
        "fin_series",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("tx_kind", sa.String(15), nullable=False),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("fin_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("fin_categories.id", ondelete="SET NULL")),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("amount", Money, nullable=False),
        sa.Column("frequency", sa.String(10), nullable=False),
        sa.Column("day", sa.Integer),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date),
        sa.Column("count", sa.Integer),
        sa.Column("generated_until", sa.Date),
        sa.Column("notes", sa.Text),
        sa.Column("import_id", sa.Integer, sa.ForeignKey("fin_imports.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("ix_fin_series_account_id", "fin_series", ["account_id"])
    op.create_table(
        "fin_loans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("series_id", sa.Integer, sa.ForeignKey("fin_series.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("loan_kind", sa.String(20), nullable=False),
        sa.Column("creditor", sa.String(120)),
        sa.Column("monthly_rate", sa.Float),
        sa.Column("informed_balance", Money),
        sa.Column("notes", sa.Text),
    )
    op.create_table(
        "fin_goals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("target", Money, nullable=False),
        sa.Column("target_date", sa.Date),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("fin_accounts.id", ondelete="SET NULL")),
        sa.Column("notes", sa.Text),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_table(
        "fin_goal_contributions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("goal_id", sa.Integer, sa.ForeignKey("fin_goals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("amount", Money, nullable=False),
        sa.Column("notes", sa.String(255)),
    )
    op.create_index("ix_fin_goal_contributions_goal_id", "fin_goal_contributions", ["goal_id"])

    with op.batch_alter_table("fin_accounts") as b:
        b.add_column(sa.Column("payment_account_id", sa.Integer,
                               sa.ForeignKey("fin_accounts.id", ondelete="SET NULL", name="fk_fin_accounts_payment_account")))
    with op.batch_alter_table("fin_categories") as b:
        b.add_column(sa.Column("parent_id", sa.Integer,
                               sa.ForeignKey("fin_categories.id", ondelete="SET NULL", name="fk_fin_categories_parent")))
    with op.batch_alter_table("fin_transactions") as b:
        b.add_column(sa.Column("kind", sa.String(15)))
        b.add_column(sa.Column("due_date", sa.Date))
        b.add_column(sa.Column("paid_at", sa.Date))
        b.add_column(sa.Column("transfer_id", sa.String(36)))
        b.add_column(sa.Column("invoice_id", sa.Integer,
                               sa.ForeignKey("fin_invoices.id", ondelete="SET NULL", name="fk_fin_transactions_invoice")))
        b.add_column(sa.Column("series_id", sa.Integer,
                               sa.ForeignKey("fin_series.id", ondelete="SET NULL", name="fk_fin_transactions_series")))
        b.create_index("ix_fin_transactions_transfer_id", ["transfer_id"])
        b.create_index("ix_fin_transactions_invoice_id", ["invoice_id"])
        b.create_index("ix_fin_transactions_series_id", ["series_id"])
    with op.batch_alter_table("fin_rules") as b:
        b.add_column(sa.Column("transfer", sa.Boolean, nullable=False, server_default=sa.false()))
        b.alter_column("category_id", existing_type=sa.Integer, nullable=True)
    with op.batch_alter_table("fin_imports") as b:
        b.add_column(sa.Column("kind", sa.String(10), nullable=False, server_default="ofx"))
        b.add_column(sa.Column("matched", sa.Text))
        b.alter_column("account_id", existing_type=sa.Integer, nullable=True)
    with op.batch_alter_table("fin_meta") as b:
        b.alter_column("value", existing_type=sa.String(200), type_=sa.Text)


def _finish_schema(bind) -> None:
    insp = sa.inspect(bind)
    uniques = {u["name"] for u in insp.get_unique_constraints("fin_categories")}
    with op.batch_alter_table("fin_categories") as b:
        if "uq_category_name_type" in uniques:
            b.drop_constraint("uq_category_name_type", type_="unique")
        b.drop_column("group")
        b.alter_column("type", new_column_name="kind", existing_type=sa.String(20), existing_nullable=False)
    with op.batch_alter_table("fin_transactions") as b:
        b.alter_column("kind", existing_type=sa.String(15), nullable=False)

    # tabelas que saíram do modelo: guardadas como fin_legacy_* se tiverem algum dado; num banco novo, apagadas
    has_data = any(bind.execute(sa.text(f"SELECT 1 FROM {t} LIMIT 1")).first() for t in legacy.RETIRED)
    for t in legacy.RETIRED:
        if has_data:
            op.rename_table(t, t.replace("fin_", "fin_legacy_", 1))
        else:
            op.drop_table(t)
    bind.execute(sa.text("DELETE FROM fin_meta WHERE key = 'schema'"))


def _seed_if_new(bind) -> None:
    from app.seed import seed
    with Session(bind=bind) as s:
        seed(s)
        s.commit()


def _save_report(bind, report: dict) -> None:
    meta = sa.table("fin_meta", sa.column("key", sa.String), sa.column("value", sa.Text))
    bind.execute(sa.delete(meta).where(meta.c.key == "migracao_v2"))
    bind.execute(sa.insert(meta).values(key="migracao_v2", value=json.dumps(report, ensure_ascii=False, default=str)))
