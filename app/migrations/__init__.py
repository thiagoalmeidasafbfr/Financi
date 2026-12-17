"""Migrações do banco (Alembic). Rodam na subida do app, uma vez só, mesmo com várias instâncias subindo juntas.

A verificação rápida (uma consulta à versão gravada) evita carregar o Alembic quando o banco já está em dia."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

HERE = Path(__file__).parent
VERSION_TABLE = "fin_alembic_version"
LOCK_ID = 7272026  # trava do PostgreSQL: só uma instância migra por vez


def _config():
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(HERE))
    return cfg


def head() -> str:
    from alembic.script import ScriptDirectory
    return ScriptDirectory.from_config(_config()).get_current_head()


def current(conn) -> str | None:
    if not inspect(conn).has_table(VERSION_TABLE):
        return None
    return conn.execute(text(f"SELECT version_num FROM {VERSION_TABLE}")).scalar()


def _quick(conn) -> str | None:
    try:
        return conn.execute(text(f"SELECT version_num FROM {VERSION_TABLE}")).scalar()
    except DBAPIError:
        conn.rollback()
        return None


def upgrade(engine=None) -> bool:
    """Leva o banco à última versão. Devolve True se migrou algo."""
    from .. import db
    engine = engine or db.engine
    target = head()
    with engine.connect() as conn:
        if _quick(conn) == target:  # caminho comum: uma consulta só (no Vercel cada uma é uma ida ao Neon)
            return False
        conn.rollback()
        sqlite = engine.dialect.name == "sqlite"
        if sqlite:  # recriar tabelas (modo batch) não pode disparar ON DELETE das chaves estrangeiras
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
        try:
            with conn.begin():
                if not sqlite:
                    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_ID})
                if current(conn) != target:  # outra instância pode ter migrado enquanto esperávamos
                    from alembic import command
                    cfg = _config()
                    cfg.attributes["connection"] = conn
                    command.upgrade(cfg, "head")
        finally:
            if sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()
    return True
