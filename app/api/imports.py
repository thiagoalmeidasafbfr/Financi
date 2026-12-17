"""Importação de extratos (OFX e CSV) e da planilha; histórico e desfazer; relatório da migração."""
from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import Invalid
from ..db import get_session
from ..models import Meta
from ..services import imports, sheet
from .deps import commit, today

router = APIRouter(prefix="/api", tags=["importação"])
MAX_BYTES = 4 * 1024 * 1024  # limite de envio do Vercel


async def _read(file: UploadFile) -> bytes:
    content = await file.read()
    if not content:
        raise Invalid("Arquivo vazio")
    if len(content) > MAX_BYTES:
        raise Invalid("Arquivo grande demais (máximo 4 MB)")
    return content


@router.post("/imports/ofx")
async def upload_ofx(file: UploadFile = File(...), account_id: int | None = Form(None), owner_id: int | None = Form(None),
                     db: Session = Depends(get_session), day: date = Depends(today)):
    content = await _read(file)
    result = imports.import_ofx(db, content, file.filename or "extrato.ofx", day, account_id, owner_id)
    return commit(db, result)


def _columns(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise Invalid("Colunas inválidas") from exc
    if not isinstance(data, dict):
        raise Invalid("Colunas inválidas")
    return data


@router.post("/imports/csv/preview")
async def preview_csv(file: UploadFile = File(...), account_id: int | None = Form(None), columns: str | None = Form(None),
                      invert: bool | None = Form(None), db: Session = Depends(get_session)):
    """Lê o CSV sem gravar nada: colunas encontradas, primeiras linhas, período e saldo, para conferir."""
    content = await _read(file)
    return imports.preview_csv(db, content, account_id, _columns(columns), invert)


@router.post("/imports/csv")
async def upload_csv(file: UploadFile = File(...), account_id: int | None = Form(None), columns: str | None = Form(None),
                     invert: bool = Form(False), use_balance: bool = Form(True), db: Session = Depends(get_session),
                     day: date = Depends(today)):
    content = await _read(file)
    result = imports.import_csv(db, content, file.filename or "extrato.csv", day, account_id, _columns(columns), invert,
                                use_balance)
    return commit(db, result)


@router.get("/imports")
def list_imports(db: Session = Depends(get_session)):
    return imports.batches(db)


@router.delete("/imports/{iid}")
def undo_import(iid: int, db: Session = Depends(get_session)):
    return commit(db, imports.undo(db, iid))


@router.get("/imports/template")
def template(db: Session = Depends(get_session)):
    return Response(sheet.build_template(db), media_type=sheet.XLSX,
                    headers={"Content-Disposition": 'attachment; filename="financi-planilha.xlsx"'})


@router.post("/imports/sheet/preview")
async def preview_sheet(file: UploadFile = File(...), mode: str = Form("adicionar"), db: Session = Depends(get_session),
                        day: date = Depends(today)):
    """Lê a planilha sem gravar nada: o que entraria, o que já está no app, o que mudou e os avisos."""
    content = await _read(file)
    return sheet.preview_workbook(db, content, file.filename or "planilha.xlsx", day, mode).__dict__


@router.post("/imports/sheet")
async def upload_sheet(file: UploadFile = File(...), mode: str = Form("adicionar"), db: Session = Depends(get_session),
                       day: date = Depends(today)):
    content = await _read(file)
    result = sheet.import_workbook(db, content, file.filename or "planilha.xlsx", day, mode)
    return commit(db, result.__dict__)


@router.get("/migration-report")
def migration_report(db: Session = Depends(get_session)):
    """O que a atualização do banco para esta versão fez (saldos conferidos, conversões, observações)."""
    row = db.scalar(select(Meta).where(Meta.key == "migracao_v2"))
    return json.loads(row.value) if row else None
