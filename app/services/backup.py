"""Backup completo: baixa todos os dados num arquivo JSON e restaura a partir dele.

O arquivo tem tudo o que o app usa (pessoas, contas e cartões, categorias e regras, lançamentos, faturas,
recorrências, parcelamentos, empréstimos, orçamentos, metas e aportes, importações, grupos do Mês a mês e o perfil).
Ficam de fora o acesso (Face ID/digital, que é de cada aparelho) e a cópia da versão anterior (fin_legacy_*).

Restaurar substitui tudo pelo conteúdo do arquivo, numa transação só: se algo falhar, nada muda.
"""
from __future__ import annotations

import gzip
import json
import zlib
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..models import Base, Meta, Passkey
from . import series

APP = "financi"
FORMAT = 1
CONFIRMATION = "RESTAURAR"
SKIP = {Passkey.__tablename__, Meta.__tablename__}
META_KEYS = ("perfil",)  # do fin_meta, só o perfil (nome e avisos) vai no backup
MAX_JSON = 80 * 1024 * 1024  # descompactado


def _tables():
    """As tabelas do app, na ordem em que podem ser gravadas (quem é apontado vem antes)."""
    return [t for t in Base.metadata.sorted_tables if t.name not in SKIP]


def _self_refs(table) -> list[str]:
    return [c.name for c in table.columns if any(fk.column.table is table for fk in c.foreign_keys)]


def _out(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    return v


def export(db: Session, today: date) -> dict:
    tables = {}
    for t in _tables():
        cols = [c.name for c in t.columns]
        rows = db.execute(select(t).order_by(*t.primary_key.columns)).all()
        tables[t.name] = {"columns": cols, "rows": [[_out(v) for v in row] for row in rows]}
    meta = db.execute(select(Meta.key, Meta.value).where(Meta.key.in_(META_KEYS))).all()
    tables[Meta.__tablename__] = {"columns": ["key", "value"], "rows": [[k, v] for k, v in meta]}
    return {"app": APP, "format": FORMAT, "exported_at": today.isoformat(), "counts": summary(tables), "tables": tables}


def summary(tables: dict) -> dict[str, int]:
    n = lambda name: len((tables.get(name) or {}).get("rows") or [])  # noqa: E731
    return {"lancamentos": n("fin_transactions"), "contas": n("fin_accounts"), "recorrencias": n("fin_series"),
            "orcamentos": n("fin_budgets"), "metas": n("fin_goals"), "pessoas": n("fin_people"), "categorias": n("fin_categories")}


def parse(content: bytes) -> dict:
    """Bytes do arquivo (JSON, ou JSON compactado em gzip pelo aparelho) → backup validado."""
    if content[:2] == b"\x1f\x8b":
        try:
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            content = d.decompress(content, MAX_JSON)
            if d.unconsumed_tail:
                raise Invalid("Backup grande demais")
            if not d.eof:
                raise Invalid("Arquivo compactado inválido ou incompleto")
        except (zlib.error, EOFError, gzip.BadGzipFile) as exc:
            raise Invalid("Arquivo compactado inválido") from exc
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Invalid("Este arquivo não é um backup do Financi") from exc
    if not isinstance(data, dict) or data.get("app") != APP or not isinstance(data.get("tables"), dict):
        raise Invalid("Este arquivo não é um backup do Financi")
    if data.get("format") != FORMAT:
        raise Invalid("Backup de uma versão do Financi que esta não reconhece")
    known = {t.name: t for t in _tables()} | {Meta.__tablename__: Meta.__table__}
    for name, block in data["tables"].items():
        table = known.get(name)
        if table is None:
            raise Invalid(f"Backup com uma tabela desconhecida ({name})")
        cols = block.get("columns") if isinstance(block, dict) else None
        rows = block.get("rows") if isinstance(block, dict) else None
        if not isinstance(cols, list) or not isinstance(rows, list) or any(not isinstance(r, list) or len(r) != len(cols) for r in rows):
            raise Invalid(f"Backup danificado ({name})")
        unknown = set(cols) - {c.name for c in table.columns}
        if unknown:
            raise Invalid(f"Backup com campos desconhecidos em {name}")
    return data


def _value(col, v):
    if v is None:
        return None
    try:
        if isinstance(col.type, DateTime):
            return datetime.fromisoformat(v)
        if isinstance(col.type, Date):
            return date.fromisoformat(v)
        if isinstance(col.type, Numeric):
            return Decimal(str(v))
        if isinstance(col.type, Boolean):
            return bool(v)
        if isinstance(col.type, Integer):
            return int(v)
    except (TypeError, ValueError, InvalidOperation) as exc:
        raise Invalid(f"Valor inválido no backup ({col.table.name}.{col.name})") from exc
    return v


def restore(db: Session, data: dict, confirmation: str) -> dict[str, int]:
    """Troca todos os dados pelos do backup (já validado por parse). A sessão é gravada por quem chama."""
    if (confirmation or "").strip().upper() != CONFIRMATION:
        raise Invalid(f"Para restaurar, digite {CONFIRMATION}")
    tables = _tables()
    blocks = data["tables"]
    # 1) apaga o que existe (referências da tabela para ela mesma primeiro)
    for t in tables:
        refs = _self_refs(t)
        if refs:
            db.execute(update(t).values({c: None for c in refs}))
    for t in reversed(tables):
        db.execute(delete(t))
    db.execute(delete(Meta).where(Meta.key.in_(META_KEYS)))
    # 2) grava na ordem das dependências; referências para a própria tabela entram depois
    for t in tables:
        block = blocks.get(t.name)
        if not block or not block["rows"]:
            continue
        refs = _self_refs(t)
        cols = [t.columns[c] for c in block["columns"]]
        rows = [{c.name: _value(c, v) for c, v in zip(cols, row, strict=True)} for row in block["rows"]]
        db.execute(insert(t), [{k: (None if k in refs else v) for k, v in r.items()} for r in rows])
        for r in rows:
            later = {k: r[k] for k in refs if r.get(k) is not None}
            if later:
                db.execute(update(t).where(t.c.id == r["id"]).values(later))
    for key, value in (blocks.get(Meta.__tablename__) or {"rows": []})["rows"]:
        if key in META_KEYS:
            db.add(Meta(key=key, value=value))
    db.flush()
    # 3) no PostgreSQL, os contadores de id continuam depois do maior id restaurado
    if db.get_bind().dialect.name == "postgresql":
        for t in tables:
            if "id" in t.columns and isinstance(t.c.id.type, Integer):
                db.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                f"COALESCE((SELECT MAX(id) FROM {t.name}), 1), (SELECT MAX(id) FROM {t.name}) IS NOT NULL)"))
    series.reset_refresh()
    return summary(blocks)


def counts_now(db: Session) -> dict[str, int]:
    names = {"lancamentos": "fin_transactions", "contas": "fin_accounts", "recorrencias": "fin_series", "orcamentos": "fin_budgets",
             "metas": "fin_goals", "pessoas": "fin_people", "categorias": "fin_categories"}
    meta = {t.name: t for t in _tables()}
    return {k: db.scalar(select(func.count()).select_from(meta[v])) or 0 for k, v in names.items()}
