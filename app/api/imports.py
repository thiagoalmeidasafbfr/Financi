"""Importação de extratos OFX e da planilha; histórico e desfazer; relatório da migração."""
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


@router.get("/imports")
def list_imports(db: Session = Depends(get_session)):
    return imports.batches(db)


@router.delete("/imports/{iid}")
def undo_import(iid: int, db: Session = Depends(get_session)):
    return commit(db, imports.undo(db, iid))


@router.get("/imports/template")
def template(db: Session = Depends(get_session)):
    return Response(sheet.build_template(db),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="financi-planilha.xlsx"'})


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
