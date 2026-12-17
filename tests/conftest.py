import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

# banco isolado para os testes (precisa vir antes de importar o app).
# TEST_DATABASE_URL permite rodar contra PostgreSQL; o banco é recriado a cada teste.
TMP = tempfile.mkdtemp()
DB_FILE = f"{TMP}/test.db"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{DB_FILE}"
os.environ.pop("ANTHROPIC_API_KEY", None)  # a IA só roda nos testes com cliente falso
os.environ.pop("FINANCI_PASSWORD", None)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import MetaData

from app import migrations
from app.core import dates
from app.db import SessionLocal, engine
from app.main import app
from app.services import series

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 11, 15)
_template: str | None = None


def fresh_database() -> None:
    """Banco novo, já migrado (com categorias e regras padrão). No SQLite copia um modelo pronto (rápido)."""
    global _template
    engine.dispose()
    if engine.dialect.name != "sqlite":
        md = MetaData()
        md.reflect(engine)
        md.drop_all(engine)
        migrations.upgrade()
        return
    if _template is None:
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        migrations.upgrade()
        engine.dispose()
        _template = f"{TMP}/template.db"
        shutil.copy(DB_FILE, _template)
    else:
        shutil.copy(_template, DB_FILE)


@pytest.fixture(autouse=True)
def frozen_today():
    dates.freeze(TODAY)
    series.reset_refresh()
    yield
    dates.freeze(None)


@pytest.fixture()
def client():
    fresh_database()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db(client):
    with SessionLocal() as s:
        yield s


# ---------------------------------------------------------------- atalhos
def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def account(client, name="Conta", kind="corrente", **kw) -> int:
    return ok(client.post("/api/accounts", json={"name": name, "kind": kind, **kw}), 201)["id"]


def card(client, name="Cartão", closing_day=5, due_day=12, credit_limit=5000, **kw) -> int:
    return account(client, name, "cartao", closing_day=closing_day, due_day=due_day, credit_limit=credit_limit, **kw)


def cat(client, name: str) -> int:
    for c in client.get("/api/categories").json():
        if c["name"] == name:
            return c["id"]
        for k in c["children"]:
            if k["name"] == name:
                return k["id"]
    raise KeyError(name)


def tx(client, status=201, **kw):
    body = {"kind": "despesa", "amount": 100, "description": "Teste", **kw}
    r = client.post("/api/transactions", json={k: (v.isoformat() if isinstance(v, date) else v) for k, v in body.items()})
    assert r.status_code == status, r.text
    return r.json()


def items(client, **params):
    return ok(client.get("/api/transactions", params={k: (v.isoformat() if isinstance(v, date) else v)
                                                      for k, v in params.items()}))


def balance(client, aid: int):
    return next(a for a in client.get("/api/accounts").json() if a["id"] == aid)["balance"]


def ofx(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(client, name: str, content: bytes | None = None, **form):
    return client.post("/api/imports/ofx", files={"file": (name, content or ofx(name), "application/x-ofx")},
                       data={k: str(v) for k, v in form.items()})
