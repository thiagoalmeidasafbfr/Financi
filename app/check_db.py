"""Confere a conexão com o banco e aplica as migrações pendentes.

Uso:  python -m app.check_db
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from . import migrations
from .config import DATABASE_URL
from .db import engine


def main() -> None:
    print("Banco:", make_url(DATABASE_URL).render_as_string(hide_password=True))
    query = "select 'SQLite ' || sqlite_version()" if engine.dialect.name == "sqlite" else "select version()"
    with engine.connect() as conn:
        print("Conectado:", conn.execute(text(query)).scalar())
        print("Versão do banco:", migrations.current(conn) or "(nenhuma)", "→ última:", migrations.head())
    print("Migrou agora." if migrations.upgrade() else "Banco já estava em dia.")
    print("Tabelas:", ", ".join(sorted(inspect(engine).get_table_names())))


if __name__ == "__main__":
    main()
