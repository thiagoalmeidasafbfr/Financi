"""Ambiente do Alembic. A conexão vem de app.migrations.upgrade() (ou do engine, pela linha de comando)."""
from alembic import context

from app import models  # noqa: F401  (registra as tabelas no Base)
from app.db import Base
from app.migrations import VERSION_TABLE

config = context.config


def run(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, version_table=VERSION_TABLE,
                      render_as_batch=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


conn = config.attributes.get("connection")
if conn is not None:
    run(conn)
else:
    from app.migrations import upgrade
    upgrade()
