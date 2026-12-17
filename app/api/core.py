"""Cadastros: pessoas, contas, categorias e regras; perfil, avisos do sino, backup e apagar tudo."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import backup, catalog, categorize, notifications, profile, reset, scope
from .deps import commit, fresh, today
from .imports import _read
from .schemas import AccountIn, CategoryIn, PersonIn, ProfileIn, ResetIn, RuleIn

router = APIRouter(prefix="/api", tags=["cadastros"])


# ---------------------------------------------------------------- pessoas
@router.get("/people")
def list_people(db: Session = Depends(get_session)):
    return [{"id": p.id, "name": p.name} for p in catalog.people(db)]


@router.post("/people", status_code=201)
def create_person(body: PersonIn, db: Session = Depends(get_session)):
    p = catalog.save_person(db, body.name)
    return commit(db, {"id": p.id, "name": p.name})


@router.put("/people/{pid}")
def rename_person(pid: int, body: PersonIn, db: Session = Depends(get_session)):
    p = catalog.save_person(db, body.name, catalog.get_person(db, pid))
    return commit(db, {"id": p.id, "name": p.name})


@router.delete("/people/{pid}", status_code=204)
def delete_person(pid: int, db: Session = Depends(get_session)):
    catalog.delete_person(db, catalog.get_person(db, pid))
    commit(db)
    return Response(status_code=204)


# ---------------------------------------------------------------- contas
@router.get("/accounts", dependencies=[Depends(fresh)])
def list_accounts(person: str | None = None, archived: bool = False, db: Session = Depends(get_session),
                  day: date = Depends(today)):
    accs = scope.accounts(db, person, active_only=not archived)
    if archived:
        accs = [a for a in accs if not a.active]
    return catalog.accounts_out(db, accs, day)


@router.post("/accounts", status_code=201)
def create_account(body: AccountIn, db: Session = Depends(get_session), day: date = Depends(today)):
    acc = catalog.save_account(db, body.data(), day)
    return commit(db, catalog.accounts_out(db, [acc], day)[0])


@router.put("/accounts/{aid}")
def update_account(aid: int, body: AccountIn, db: Session = Depends(get_session), day: date = Depends(today)):
    acc = catalog.save_account(db, body.data(), day, catalog.get_account(db, aid))
    return commit(db, catalog.accounts_out(db, [acc], day)[0])


@router.delete("/accounts/{aid}")
def delete_account(aid: int, db: Session = Depends(get_session)):
    n = catalog.delete_account(db, catalog.get_account(db, aid))
    return commit(db, {"removed": n})


# ---------------------------------------------------------------- categorias
@router.get("/categories")
def list_categories(db: Session = Depends(get_session)):
    return catalog.categories_tree(db)


@router.post("/categories", status_code=201)
def create_category(body: CategoryIn, db: Session = Depends(get_session)):
    c = catalog.save_category(db, body.data())
    return commit(db, {"id": c.id, "name": c.name, "kind": c.kind, "parent_id": c.parent_id, "active": c.active})


@router.put("/categories/{cid}")
def update_category(cid: int, body: CategoryIn, db: Session = Depends(get_session)):
    c = catalog.save_category(db, body.data(), catalog.get_category(db, cid))
    return commit(db, {"id": c.id, "name": c.name, "kind": c.kind, "parent_id": c.parent_id, "active": c.active})


@router.delete("/categories/{cid}", status_code=204)
def delete_category(cid: int, move_to: int | None = None, db: Session = Depends(get_session)):
    catalog.delete_category(db, catalog.get_category(db, cid), move_to)
    commit(db)
    return Response(status_code=204)


# ---------------------------------------------------------------- regras
@router.get("/rules")
def list_rules(db: Session = Depends(get_session)):
    return categorize.rules(db)


@router.post("/rules", status_code=201)
def create_rule(body: RuleIn, db: Session = Depends(get_session)):
    r = categorize.save_rule(db, body.data())
    return commit(db, {"id": r.id})


@router.put("/rules/{rid}")
def update_rule(rid: int, body: RuleIn, db: Session = Depends(get_session)):
    r = categorize.save_rule(db, body.data(), categorize.get_rule(db, rid))
    return commit(db, {"id": r.id})


@router.delete("/rules/{rid}", status_code=204)
def delete_rule(rid: int, db: Session = Depends(get_session)):
    db.delete(categorize.get_rule(db, rid))
    commit(db)
    return Response(status_code=204)


@router.post("/rules/apply")
def apply_rules(db: Session = Depends(get_session)):
    return commit(db, {"changed": categorize.reapply(db)})


# ---------------------------------------------------------------- perfil e avisos
@router.get("/profile")
def get_profile(db: Session = Depends(get_session)):
    return profile.get(db)


@router.put("/profile")
def put_profile(body: ProfileIn, db: Session = Depends(get_session)):
    return commit(db, profile.update(db, body.data()))


@router.get("/notifications", dependencies=[Depends(fresh)])
def get_notifications(person: str | None = None, db: Session = Depends(get_session), day: date = Depends(today)):
    """Os avisos do sino, calculados agora (o aparelho guarda quais já viu e quais dispensou)."""
    return notifications.build(db, person, day)


# ---------------------------------------------------------------- apagar a base inteira
@router.get("/reset")
def reset_preview(db: Session = Depends(get_session)):
    """O que existe hoje e sairia ao apagar."""
    return reset.counts(db)


@router.post("/reset")
def reset_all(body: ResetIn, db: Session = Depends(get_session)):
    """Apaga todos os dados e cadastros (fica só o acesso). Pede a palavra de confirmação."""
    return commit(db, {"removed": reset.wipe(db, body.confirmation)})


# ---------------------------------------------------------------- backup
@router.get("/backup")
def download_backup(db: Session = Depends(get_session), day: date = Depends(today)):
    """Todos os dados num arquivo JSON (vai compactado na rede; o navegador salva o JSON)."""
    return JSONResponse(backup.export(db, day),
                        headers={"Content-Disposition": f'attachment; filename="financi-backup-{day.isoformat()}.json"'})


@router.get("/backup/counts")
def backup_counts(db: Session = Depends(get_session)):
    return backup.counts_now(db)


@router.post("/backup/restore")
async def restore_backup(file: UploadFile = File(...), confirmation: str = Form(""), db: Session = Depends(get_session)):
    """Substitui todos os dados pelos do arquivo (JSON ou JSON compactado). Pede a palavra de confirmação."""
    data = backup.parse(await _read(file))
    return commit(db, {"restored": backup.restore(db, data, confirmation)})
