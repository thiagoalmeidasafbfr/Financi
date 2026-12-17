"""Lançamentos: busca com filtros, criar, editar, excluir, pagar, categorizar e exportar."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..db import get_session
from ..models import Account, Category, Transaction
from ..services import categorize, ledger, reports, sheet
from .deps import commit, fresh, today
from .schemas import BulkCategory, BulkIds, PayIn, TransactionIn, TransactionPatch

router = APIRouter(prefix="/api/transactions", tags=["lançamentos"])
Scope = Literal["one", "next", "all"]


def _filters(start: date | None = None, end: date | None = None, account_id: int | None = None,
             category_id: int | None = None, kind: Literal["despesa", "receita", "transferencia"] | None = None,
             status: Literal["pago", "pendente", "atrasado"] | None = None, q: str | None = None, person: str | None = None,
             review: bool = False, series_id: int | None = None, invoice_id: int | None = None,
             import_id: int | None = None, ids: str | None = Query(None, max_length=8000)) -> dict:
    return {"ids": _ids(ids), "start": start, "end": end, "account_id": account_id, "category_id": category_id, "kind": kind,
            "status": status, "q": q, "person": person, "review": review, "series_id": series_id,
            "invoice_id": invoice_id, "import_id": import_id}


def _ids(raw: str | None) -> list[int] | None:
    """"1,2,3" → [1, 2, 3] (os lançamentos de uma célula do Mês a mês)."""
    if not raw:
        return None
    try:
        return [int(x) for x in raw.split(",") if x.strip()][:1000]
    except ValueError:
        raise Invalid("Lista de lançamentos inválida") from None


Filters = Depends(_filters)


@router.get("", dependencies=[Depends(fresh)])
def search(f: dict = Filters, limit: int = Query(500, ge=1, le=2000), offset: int = Query(0, ge=0),
           db: Session = Depends(get_session), day: date = Depends(today)):
    return ledger.search(db, f, day, limit, offset)


@router.get("/export.csv")
def export(f: dict = Filters, db: Session = Depends(get_session), day: date = Depends(today)):
    return Response(reports.export_csv(db, f, day), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="lancamentos-{day.isoformat()}.csv"'})


@router.get("/export.xlsx")
def export_xlsx(f: dict = Filters, db: Session = Depends(get_session), day: date = Depends(today)):
    """Despesas e receitas dos filtros no formato da planilha de importação (edita, acrescenta e importa de volta)."""
    content, _n = sheet.export_entries(db, f, day)
    return Response(content, media_type=sheet.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="lancamentos-{day.isoformat()}.xlsx"'})


@router.get("/quick")
def quick(db: Session = Depends(get_session), day: date = Depends(today)):
    """Para o formulário: categorias mais usadas por tipo e a conta do último lançamento feito à mão.
    Contam os lançamentos avulsos dos últimos 6 meses (recorrências, parcelas e empréstimos já se lançam sozinhos)."""
    since = day - timedelta(days=180)
    uses = Counter(dict(db.execute(select(Transaction.category_id, func.count()).where(
        Transaction.date >= since, Transaction.date <= day, Transaction.series_id.is_(None),
        Transaction.category_id.is_not(None)).group_by(Transaction.category_id)).all()))
    cats = list(db.scalars(select(Category).where(Category.active.is_(True))))
    frequent = {k: [c.id for c in sorted((c for c in cats if c.kind == k and uses[c.id]), key=lambda c: -uses[c.id])[:8]]
                for k in ("despesa", "receita")}
    last = db.scalar(select(Transaction.account_id).join(Account).where(
        Transaction.import_id.is_(None), Transaction.dedupe_key.like("man-%"), Transaction.kind != "transferencia",
        Account.active.is_(True))
        .order_by(Transaction.id.desc()).limit(1))
    if last is None:
        last = db.scalar(select(Account.id).where(Account.active.is_(True)).order_by(Account.kind == "cartao", Account.id).limit(1))
    return {"frequent": frequent, "account_id": last}


@router.get("/guess")
def guess(description: str, kind: Literal["despesa", "receita"] = "despesa", db: Session = Depends(get_session)):
    return {"category_id": categorize.guess(db, description, kind)}


@router.post("", status_code=201)
def create(body: TransactionIn, db: Session = Depends(get_session), day: date = Depends(today)):
    data = body.data()
    if "repeat" in data and data["repeat"] is not None:
        data["repeat"] = body.repeat.model_dump()
    txs = ledger.create(db, data, day)
    db.commit()
    return {"created": len(txs), "items": ledger.out_many(db, txs[:1], day)}


@router.get("/{tid}")
def get_one(tid: int, db: Session = Depends(get_session), day: date = Depends(today)):
    tx = ledger.get(db, tid)
    sides = ledger.out_many(db, [tx], day)
    return sides[0]


@router.put("/{tid}")
def update(tid: int, body: TransactionPatch, scope: Scope = "one", db: Session = Depends(get_session),
           day: date = Depends(today)):
    tx = ledger.update(db, tid, body.data(), day, scope)
    db.commit()
    return ledger.out_many(db, [tx], day)[0]


@router.delete("/{tid}")
def delete(tid: int, scope: Scope = "one", db: Session = Depends(get_session), day: date = Depends(today)):
    return commit(db, {"removed": ledger.delete(db, tid, day, scope)})


@router.post("/{tid}/pay")
def pay(tid: int, body: PayIn, db: Session = Depends(get_session), day: date = Depends(today)):
    tx = ledger.pay(db, tid, day, body.paid_at, body.amount)
    db.commit()
    return ledger.out_many(db, [tx], day)[0]


@router.post("/bulk-delete")
def bulk_delete(body: BulkIds, db: Session = Depends(get_session), day: date = Depends(today)):
    """Exclui vários lançamentos (cada um só ele; transferência leva os dois lados)."""
    return commit(db, {"removed": ledger.bulk_delete(db, body.ids, day)})


@router.post("/bulk-category")
def bulk_category(body: BulkCategory, db: Session = Depends(get_session)):
    return commit(db, {"updated": ledger.bulk_category(db, body.ids, body.category_id)})


@router.post("/categorize-ai")
def categorize_ai(db: Session = Depends(get_session)):
    """Pede à IA a categoria dos importados ainda sem categoria."""
    txs = list(db.scalars(select(Transaction).where(Transaction.category_id.is_(None), Transaction.import_id.is_not(None),
                                                    Transaction.kind != "transferencia", Transaction.reviewed.is_(False))))
    return commit(db, {"pending": len(txs), "categorized": categorize.apply_ai(db, txs)})
