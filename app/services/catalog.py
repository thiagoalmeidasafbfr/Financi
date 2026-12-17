"""Cadastros: pessoas, contas (e cartões) e categorias com subcategorias."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..core.errors import Conflict, Invalid, NotFound
from ..core.money import ZERO, D
from ..integrations.text import normalize_description as norm
from ..models import ACCOUNT_KINDS, CATEGORY_KINDS, LIQUID_KINDS, Account, Budget, Category, Person, Rule, Series, Transaction
from . import cards, ledger


# ---------------------------------------------------------------- pessoas
def people(db: Session) -> list[Person]:
    return list(db.scalars(select(Person).order_by(Person.name)))


def save_person(db: Session, name: str, person: Person | None = None) -> Person:
    name = (name or "").strip()
    if not name:
        raise Invalid("Informe o nome")
    clash = db.scalar(select(Person).where(func.lower(Person.name) == func.lower(name)))
    if clash is not None and clash is not person:
        raise Conflict("Já existe uma pessoa com esse nome")
    person = person or Person()
    person.name = name[:80]
    db.add(person)
    db.flush()
    return person


def get_person(db: Session, pid: int) -> Person:
    p = db.get(Person, pid)
    if p is None:
        raise NotFound("Pessoa não encontrada")
    return p


def delete_person(db: Session, person: Person) -> None:
    db.execute(update(Account).where(Account.owner_id == person.id).values(owner_id=None))
    db.delete(person)
    db.flush()


# ---------------------------------------------------------------- contas
def get_account(db: Session, aid: int) -> Account:
    a = db.get(Account, aid)
    if a is None:
        raise NotFound("Conta não encontrada")
    return a


def accounts_out(db: Session, accs: list[Account], today: date) -> list[dict]:
    bal = ledger.balances(db, accs)
    used = cards.committed(db, [a.id for a in accs if a.is_card])
    counts = dict(db.execute(select(Transaction.account_id, func.count()).where(
        Transaction.account_id.in_([a.id for a in accs])).group_by(Transaction.account_id)).all()) if accs else {}
    out = []
    for a in accs:
        item = {"id": a.id, "name": a.name, "institution": a.institution, "kind": a.kind, "owner_id": a.owner_id,
                "opening_balance": D(a.opening_balance), "active": a.active, "balance": bal.get(a.id, ZERO),
                "transactions": counts.get(a.id, 0), "linked": bool(a.acct_id)}
        if a.is_card:
            limit = D(a.credit_limit) if a.credit_limit is not None else None
            item.update(closing_day=a.closing_day, due_day=a.due_day, credit_limit=limit,
                        payment_account_id=a.payment_account_id, limit_used=used.get(a.id, ZERO),
                        limit_available=(limit - used.get(a.id, ZERO)) if limit is not None else None)
        out.append(item)
    return out


def _day(v, what: str) -> int:
    try:
        d = int(v)
    except (TypeError, ValueError):
        raise Invalid(f"Informe o dia de {what} do cartão") from None
    if not 1 <= d <= 31:
        raise Invalid(f"Dia de {what}: de 1 a 31")
    return d


def save_account(db: Session, data: dict, today: date, acc: Account | None = None) -> Account:
    new = acc is None
    acc = acc or Account()
    kind = data.get("kind", acc.kind if not new else None)
    if kind not in ACCOUNT_KINDS:
        raise Invalid("Tipo de conta inválido")
    if not new and (kind == "cartao") != acc.is_card and db.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.account_id == acc.id)):
        raise Invalid("Uma conta com lançamentos não pode virar cartão (nem o contrário)")
    if "name" in data or new:
        name = (data.get("name") or "").strip()
        if not name:
            raise Invalid("Dê um nome à conta")
        acc.name = name[:120]
    acc.kind = kind
    if "institution" in data:
        acc.institution = (data["institution"] or "").strip()[:120] or None
    if "owner_id" in data:
        if data["owner_id"] is not None:
            get_person(db, data["owner_id"])
        acc.owner_id = data["owner_id"]
    if "opening_balance" in data or new:
        acc.opening_balance = D(data.get("opening_balance"))
    if "active" in data:
        acc.active = bool(data["active"])
    reconfigure = False
    if kind == "cartao":
        closing = _day(data.get("closing_day", acc.closing_day), "fechamento")
        due = _day(data.get("due_day", acc.due_day), "vencimento")
        reconfigure = not new and (closing, due) != (acc.closing_day, acc.due_day)
        acc.closing_day, acc.due_day = closing, due
        if "credit_limit" in data:
            limit = data["credit_limit"]
            acc.credit_limit = D(limit) if limit not in (None, "") else None
            if acc.credit_limit is not None and acc.credit_limit < 0:
                raise Invalid("Limite não pode ser negativo")
        if "payment_account_id" in data:
            pid = data["payment_account_id"]
            if pid is not None:
                pay_acc = get_account(db, pid)
                if pay_acc.kind not in LIQUID_KINDS:
                    raise Invalid("A fatura é paga por uma conta corrente, poupança ou carteira")
            acc.payment_account_id = pid
    else:
        acc.closing_day = acc.due_day = acc.credit_limit = acc.payment_account_id = None
    db.add(acc)
    db.flush()
    if reconfigure:
        cards.reconfigure(db, acc, today)
    return acc


def delete_account(db: Session, acc: Account) -> int:
    """Exclui a conta e todos os lançamentos dela (para guardar o histórico, arquive em vez de excluir)."""
    n = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.account_id == acc.id)) or 0
    transfer_ids = list(db.scalars(select(Transaction.transfer_id).where(Transaction.account_id == acc.id,
                                                                        Transaction.transfer_id.is_not(None))))
    if transfer_ids:  # o outro lado das transferências vira lançamento comum
        for t in db.scalars(select(Transaction).where(Transaction.transfer_id.in_(transfer_ids),
                                                      Transaction.account_id != acc.id)):
            t.transfer_id, t.invoice_id = None, None
    for s in db.scalars(select(Series).where(Series.account_id == acc.id)):
        db.delete(s)
    db.execute(update(Account).where(Account.payment_account_id == acc.id).values(payment_account_id=None))
    db.flush()
    db.execute(Transaction.__table__.delete().where(Transaction.account_id == acc.id))
    db.delete(acc)
    db.flush()
    return n


# ---------------------------------------------------------------- categorias
def get_category(db: Session, cid: int) -> Category:
    c = db.get(Category, cid)
    if c is None:
        raise NotFound("Categoria não encontrada")
    return c


def categories_tree(db: Session) -> list[dict]:
    cats = list(db.scalars(select(Category).order_by(Category.sort_order, Category.name)))
    uses = dict(db.execute(select(Transaction.category_id, func.count()).where(Transaction.category_id.is_not(None))
                           .group_by(Transaction.category_id)).all())
    out = []
    for c in (c for c in cats if c.parent_id is None):
        kids = [{"id": k.id, "name": k.name, "kind": k.kind, "parent_id": c.id, "active": k.active, "uses": uses.get(k.id, 0)}
                for k in cats if k.parent_id == c.id]
        out.append({"id": c.id, "name": c.name, "kind": c.kind, "parent_id": None, "active": c.active,
                    "uses": uses.get(c.id, 0), "children": kids})
    return out


def save_category(db: Session, data: dict, cat: Category | None = None) -> Category:
    new = cat is None
    cat = cat or Category()
    kind = data.get("kind", cat.kind if not new else "despesa")
    if kind not in CATEGORY_KINDS:
        raise Invalid("Categoria é de despesa ou de receita")
    if not new and kind != cat.kind and db.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.category_id == cat.id)):
        raise Invalid("Categoria com lançamentos não muda de tipo")
    parent_id = data.get("parent_id", cat.parent_id if not new else None)
    if parent_id is not None:
        parent = get_category(db, parent_id)
        if parent.parent_id is not None:
            raise Invalid("Subcategoria fica dentro de uma categoria principal (um nível só)")
        if parent.kind != kind:
            raise Invalid("A subcategoria tem o mesmo tipo da categoria principal")
        if not new and (parent.id == cat.id or db.scalar(select(func.count()).select_from(Category)
                                                         .where(Category.parent_id == cat.id))):
            raise Invalid("Uma categoria com subcategorias não pode virar subcategoria")
    if "name" in data or new:
        name = (data.get("name") or "").strip()
        if not name:
            raise Invalid("Dê um nome à categoria")
        siblings = db.scalars(select(Category).where(Category.kind == kind, Category.parent_id.is_(None) if parent_id is None
                                                     else Category.parent_id == parent_id))
        if any(norm(s.name) == norm(name) and s is not cat for s in siblings):
            raise Conflict("Já existe uma categoria com esse nome aqui")
        cat.name = name[:80]
    cat.kind, cat.parent_id = kind, parent_id
    if "active" in data:
        cat.active = bool(data["active"])
    if "sort_order" in data:
        cat.sort_order = int(data["sort_order"] or 0)
    db.add(cat)
    db.flush()
    return cat


def delete_category(db: Session, cat: Category, move_to: int | None) -> None:
    """Exclui a categoria; lançamentos, recorrências, orçamentos e regras passam para `move_to` (ou ficam sem categoria)."""
    target = get_category(db, move_to) if move_to else None
    if target is not None and (target.id == cat.id or target.kind != cat.kind or target.parent_id == cat.id):
        raise Invalid("Escolha outra categoria do mesmo tipo para receber os lançamentos")
    ids = [cat.id, *db.scalars(select(Category.id).where(Category.parent_id == cat.id))]
    tid = target.id if target else None
    db.execute(update(Transaction).where(Transaction.category_id.in_(ids)).values(category_id=tid))
    db.execute(update(Series).where(Series.category_id.in_(ids)).values(category_id=tid))
    if target is None:
        db.execute(Rule.__table__.delete().where(Rule.category_id.in_(ids)))
        db.execute(Budget.__table__.delete().where(Budget.category_id.in_(ids)))
    else:
        db.execute(update(Rule).where(Rule.category_id.in_(ids)).values(category_id=tid))
        for b in db.scalars(select(Budget).where(Budget.category_id.in_(ids))):
            clash = db.scalar(select(Budget).where(Budget.category_id == tid, Budget.month.is_(None) if b.month is None
                                                   else Budget.month == b.month))
            if clash is not None:
                clash.amount = D(clash.amount) + D(b.amount)
                db.delete(b)
            else:
                b.category_id = tid
            db.flush()
    for cid in reversed(ids):
        db.delete(db.get(Category, cid))
    db.flush()
