"""IA a serviço da pessoa: assistente que responde sobre os dados e leitura de recibo por foto.

As duas só funcionam com ANTHROPIC_API_KEY; sem ela respondem 400 com a explicação (a interface nem mostra os botões).
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import assistant, receipts
from .deps import fresh, today
from .imports import _read
from .schemas import ChatIn

router = APIRouter(prefix="/api", tags=["ia"])


@router.post("/assistant", dependencies=[Depends(fresh)])
def ask(body: ChatIn, db: Session = Depends(get_session), day: date = Depends(today)):
    """Uma resposta do assistente para a conversa (que vive no aparelho e vem inteira a cada pergunta)."""
    return assistant.answer(db, body.person, [m.model_dump() for m in body.messages], day)


@router.post("/receipt")
async def read_receipt(file: UploadFile = File(...), db: Session = Depends(get_session), day: date = Depends(today)):
    """Lê a foto de um comprovante e devolve os campos para o formulário de lançamento (nada é gravado aqui)."""
    content = await _read(file)
    return receipts.read(db, content, (file.content_type or "").split(";")[0].strip().lower(), day)
