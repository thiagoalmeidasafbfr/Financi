"""Esquema da versão anterior (commit 7b3eeaa), congelado: usado só pelas migrações.

A migração 0001 garante que um banco antigo (de qualquer versão anterior) tenha todas essas tabelas e colunas, e
um banco novo também (assim a migração 0002 sempre parte do mesmo ponto). Não importa app.models de propósito:
o modelo atual muda, este arquivo não."""
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    inspect,
    text,
)

metadata = MetaData()
Money = Numeric(14, 2)

people = Table(
    "fin_people", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), unique=True, nullable=False),
)

accounts = Table(
    "fin_accounts", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(120), nullable=False),
    Column("institution", String(120)),
    Column("kind", String(20), nullable=False, default="corrente"),
    Column("owner_id", Integer, ForeignKey("fin_people.id", ondelete="SET NULL")),
    Column("bank_id", String(40)),
    Column("acct_id", String(60), index=True),
    Column("opening_balance", Money, nullable=False, default=0),
    Column("closing_day", Integer),
    Column("due_day", Integer),
    Column("credit_limit", Money),
    Column("active", Boolean, nullable=False, default=True),
)

categories = Table(
    "fin_categories", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("group", String(60), nullable=False),
    Column("type", String(20), nullable=False, default="despesa"),
    Column("sort_order", Integer, nullable=False, default=0),
    Column("active", Boolean, nullable=False, default=True),
    UniqueConstraint("name", "type", name="uq_category_name_type"),
)

imports = Table(
    "fin_imports", metadata,
    Column("id", Integer, primary_key=True),
    Column("account_id", Integer, ForeignKey("fin_accounts.id", ondelete="CASCADE"), nullable=False),
    Column("filename", String(255), nullable=False),
    Column("created_at", DateTime, server_default=func.now()),
    Column("period_start", Date),
    Column("period_end", Date),
    Column("total", Integer, nullable=False, default=0),
    Column("new", Integer, nullable=False, default=0),
    Column("duplicates", Integer, nullable=False, default=0),
    Column("by_rule", Integer, nullable=False, default=0),
    Column("by_ai", Integer, nullable=False, default=0),
    Column("uncategorized", Integer, nullable=False, default=0),
    Column("balance", Money),
    Column("balance_date", Date),
)

transactions = Table(
    "fin_transactions", metadata,
    Column("id", Integer, primary_key=True),
    Column("account_id", Integer, ForeignKey("fin_accounts.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("date", Date, nullable=False, index=True),
    Column("amount", Money, nullable=False),
    Column("description", String(255), nullable=False),
    Column("merchant", String(120), nullable=False, index=True),
    Column("category_id", Integer, ForeignKey("fin_categories.id", ondelete="SET NULL")),
    Column("categorized_by", String(10)),
    Column("confidence", Float),
    Column("reviewed", Boolean, nullable=False, default=False),
    Column("installment_n", Integer),
    Column("installment_total", Integer),
    Column("dedupe_key", String(120), nullable=False),
    Column("import_id", Integer, ForeignKey("fin_imports.id", ondelete="SET NULL")),
    Column("notes", Text),
    Column("created_at", DateTime, server_default=func.now()),
    UniqueConstraint("account_id", "dedupe_key", name="uq_tx_dedupe"),
)

rules = Table(
    "fin_rules", metadata,
    Column("id", Integer, primary_key=True),
    Column("pattern", String(120), nullable=False),
    Column("match", String(10), nullable=False, default="exact"),
    Column("category_id", Integer, ForeignKey("fin_categories.id", ondelete="CASCADE"), nullable=False),
    Column("source", String(12), nullable=False, default="aprendida"),
    Column("hits", Integer, nullable=False, default=0),
    Column("created_at", DateTime, server_default=func.now()),
    UniqueConstraint("pattern", "match", name="uq_rule_pattern"),
)

budgets = Table(
    "fin_budgets", metadata,
    Column("id", Integer, primary_key=True),
    Column("category_id", Integer, ForeignKey("fin_categories.id", ondelete="CASCADE"), nullable=False),
    Column("month", Date),
    Column("amount", Money, nullable=False),
    UniqueConstraint("category_id", "month", name="uq_budget"),
)

debts = Table(
    "fin_debts", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(120), nullable=False),
    Column("kind", String(20), nullable=False, default="emprestimo"),
    Column("creditor", String(120)),
    Column("owner_id", Integer, ForeignKey("fin_people.id", ondelete="SET NULL")),
    Column("installment", Money, nullable=False, default=0),
    Column("monthly_rate", Numeric(12, 6)),
    Column("first_due", Date),
    Column("total_installments", Integer),
    Column("balance", Money),
    Column("match_pattern", String(120)),
    Column("notes", Text),
    Column("active", Boolean, nullable=False, default=True),
)

planned = Table(
    "fin_planned", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(120), nullable=False),
    Column("kind", String(10), nullable=False, default="despesa"),
    Column("category_id", Integer, ForeignKey("fin_categories.id", ondelete="SET NULL")),
    Column("amount", Money, nullable=False),
    Column("recurrence", String(10), nullable=False, default="mensal"),
    Column("start_month", Date, nullable=False),
    Column("end_month", Date),
    Column("due_day", Integer),
    Column("owner_id", Integer, ForeignKey("fin_people.id", ondelete="SET NULL")),
    Column("match_pattern", String(120)),
    Column("notes", Text),
    Column("active", Boolean, nullable=False, default=True),
    Column("created_at", DateTime, server_default=func.now()),
)

planned_changes = Table(
    "fin_planned_changes", metadata,
    Column("id", Integer, primary_key=True),
    Column("planned_id", Integer, ForeignKey("fin_planned.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("month", Date, nullable=False),
    Column("amount", Money),
    Column("moved_to", Date),
    Column("skipped", Boolean, nullable=False, default=False),
    Column("paid", Boolean),
    Column("paid_on", Date),
    UniqueConstraint("planned_id", "month", name="uq_fin_planned_change"),
)

groupings = Table(
    "fin_groupings", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("sort_order", Integer, nullable=False, default=0),
)

grouping_members = Table(
    "fin_grouping_members", metadata,
    Column("id", Integer, primary_key=True),
    Column("grouping_id", Integer, ForeignKey("fin_groupings.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("ref", String(160), nullable=False),
    UniqueConstraint("grouping_id", "ref", name="uq_fin_grouping_member"),
)

passkeys = Table(
    "fin_passkeys", metadata,
    Column("id", Integer, primary_key=True),
    Column("credential_id", String(512), unique=True, nullable=False),
    Column("public_key", LargeBinary, nullable=False),
    Column("sign_count", Integer, nullable=False, default=0),
    Column("label", String(80), nullable=False),
    Column("created_at", DateTime, server_default=func.now()),
    Column("last_used_at", DateTime),
)

meta = Table(
    "fin_meta", metadata,
    Column("key", String(40), primary_key=True),
    Column("value", String(200), nullable=False),
)

actions = Table(
    "fin_actions", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("kind", String(12), nullable=False, default="ajuste"),
    Column("active", Boolean, nullable=False, default=False),
    Column("debt_id", Integer, ForeignKey("fin_debts.id", ondelete="CASCADE"), unique=True),
    Column("month", Date),
    Column("notes", Text),
    Column("sort_order", Integer, nullable=False, default=0),
    Column("created_at", DateTime, server_default=func.now()),
)

action_lines = Table(
    "fin_action_lines", metadata,
    Column("id", Integer, primary_key=True),
    Column("action_id", Integer, ForeignKey("fin_actions.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("position", Integer, nullable=False, default=0),
    Column("month", Date, nullable=False),
    Column("label", String(120), nullable=False),
    Column("op", String(12), nullable=False, default="somar"),
    Column("direction", String(8), nullable=False, default="entrada"),
    Column("amount", Money),
    Column("factor", Float),
    Column("base", String(120)),
    Column("base_month", Date),
    Column("target", String(120)),
)

# tabelas que deixam de existir no modelo novo (viram fin_legacy_* se tiverem dados)
RETIRED = ("fin_grouping_members", "fin_groupings", "fin_action_lines", "fin_actions", "fin_planned_changes",
           "fin_planned", "fin_debts")


def ensure(bind) -> list[str]:
    """Cria as tabelas antigas que faltarem e acrescenta colunas que faltarem (como a versão anterior fazia)."""
    metadata.create_all(bind, checkfirst=True)
    insp = inspect(bind)
    added = []
    for t in metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(t.name)}
        for col in t.columns:
            if col.name not in have:
                kind = col.type.compile(dialect=bind.dialect)
                bind.execute(text(f'ALTER TABLE {t.name} ADD COLUMN "{col.name}" {kind}'))
                added.append(f"{t.name}.{col.name}")
    return added
