"""Livro-caixa: criar, editar, excluir e pagar lançamentos; transferências; saldos; busca com filtros.

Tudo o que mexe com dinheiro é um lançamento (Transaction): despesa, receita ou um dos lados de uma transferência.
Saldo da conta = saldo inicial + lançamentos efetivados (paid_at preenchido). Pendente = previsto/a pagar."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session

from ..core.errors import Invalid, NotFound
from ..core.money import ZERO, D, split
from ..integrations.text import merchant_key
from ..models import Account, Category, Invoice, Series, Transaction
from . import cards, categorize, scope, series

KINDS = ("despesa", "receita", "transferencia")
SCOPES = ("one", "next", "all")
STATUSES = ("pago", "pendente", "atrasado")
PAIR_DAYS = 5  # dois lados de uma transferência importados em dias próximos


def new_key() -> str:
    return f"man-{uuid.uuid4().hex}"


def get(db: Session, tid: int) -> Transaction:
    tx = db.get(Transaction, tid)
    if tx is None:
        raise NotFound("Lançamento não encontrado")
    return tx


def status(tx: Transaction, today: date) -> str:
    if tx.paid_at is not None:
        return "pago"
    return "atrasado" if (tx.due_date or tx.date) < today else "pendente"


def balances(db: Session, accounts: list[Account]) -> dict[int, Decimal]:
    """Saldo de cada conta: saldo inicial + o que já foi efetivado."""
    if not accounts:
        return {}
    rows = db.execute(select(Transaction.account_id, func.coalesce(func.sum(Transaction.amount), 0))
                      .where(Transaction.account_id.in_([a.id for a in accounts]), Transaction.paid_at.is_not(None))
                      .group_by(Transaction.account_id)).all()
    moved = {aid: D(v) for aid, v in rows}
    return {a.id: D(a.opening_balance) + moved.get(a.id, ZERO) for a in accounts}


# ---------------------------------------------------------------- validação
def _account(db: Session, account_id, what: str = "a conta") -> Account:
    acc = db.get(Account, account_id) if account_id is not None else None
    if acc is None:
        raise Invalid(f"Escolha {what}")
    if not acc.active:
        raise Invalid(f"A conta {acc.name} está arquivada")
    return acc


def _category(db: Session, category_id, kind: str) -> Category | None:
    if category_id is None:
        return None
    cat = db.get(Category, category_id)
    if cat is None:
        raise Invalid("Categoria não encontrada")
    if cat.kind != kind:
        raise Invalid(f"A categoria {cat.name} é de {cat.kind}, não de {kind}")
    return cat


def _amount(value) -> Decimal:
    v = D(value)
    if v <= 0:
        raise Invalid("Informe um valor maior que zero")
    return v


def _paid_at(acc: Account, d: date, paid: bool, paid_at: date | None, today: date) -> date | None:
    if acc.is_card or not paid:
        return None
    p = paid_at or d
    if p > today:
        raise Invalid("Lançamento com data futura fica pendente: desmarque “pago” (marque quando acontecer)")
    return p


def _signed(kind: str, value) -> Decimal:
    return series.signed(kind, _amount(value))


# ---------------------------------------------------------------- criar
def create(db: Session, data: dict, today: date) -> list[Transaction]:
    """Cria um lançamento (ou a transferência, a recorrência, as parcelas). Devolve os lançamentos criados."""
    kind = data.get("kind")
    if kind not in KINDS:
        raise Invalid("Tipo inválido: despesa, receita ou transferência")
    amount = _amount(data.get("amount"))
    d = data.get("date") or today
    acc = _account(db, data.get("account_id"))
    desc = (data.get("description") or "").strip()[:255]
    notes = (data.get("notes") or "").strip() or None
    paid = data.get("paid", d <= today)
    repeat, n = data.get("repeat"), data.get("installments")

    if kind == "transferencia":
        if repeat or n:
            raise Invalid("Transferência não se repete nem é parcelada")
        to = _account(db, data.get("to_account_id"), "a conta de destino")
        if to.id == acc.id:
            raise Invalid("Escolha contas diferentes")
        if acc.is_card:
            raise Invalid("Transferência sai de uma conta; para pagar a fatura, transfira da conta para o cartão")
        if to.is_card:
            inv = cards.get_invoice(db, data["invoice_id"]) if data.get("invoice_id") else cards.Invoices(db).to_pay(to, d)
            if inv.account_id != to.id:
                raise Invalid("A fatura não é deste cartão")
            tid = cards.pay(db, inv, acc.id, amount, d, paid, today)
        else:
            tid = transfer(db, acc, to, amount, d, desc or f"Transferência para {to.name}", paid, today, notes)
        return list(db.scalars(select(Transaction).where(Transaction.transfer_id == tid)))

    cat = _category(db, data.get("category_id"), kind)
    desc = desc or (cat.name if cat else kind.capitalize())
    paid_at = _paid_at(acc, d, paid, data.get("paid_at"), today)
    if repeat and n:
        raise Invalid("Escolha repetir ou parcelar, não os dois")
    if n:
        if not 2 <= n <= series.MAX_COUNT:
            raise Invalid("Parcelamento: de 2 a 480 parcelas")
        parts = split(amount, n)
        s = series.create(db, kind="parcelado", tx_kind=kind, account=acc, description=desc, amount=parts[0],
                          start_date=d, today=today, count=n, category_id=cat.id if cat else None, notes=notes,
                          first_paid_at=paid_at, amounts=parts)
        return series.occurrences(db, s)
    if repeat:
        s = series.create(db, kind="recorrente", tx_kind=kind, account=acc, description=desc, amount=amount, start_date=d,
                          today=today, frequency=repeat.get("frequency") or "mensal", count=repeat.get("count"),
                          end_date=repeat.get("until"), category_id=cat.id if cat else None, notes=notes,
                          first_paid_at=paid_at)
        return series.occurrences(db, s)
    tx = Transaction(kind=kind, account_id=acc.id, date=d, due_date=None if acc.is_card else data.get("due_date"),
                     paid_at=paid_at, amount=series.signed(kind, amount), description=desc, merchant=merchant_key(desc),
                     category_id=cat.id if cat else None, categorized_by="manual" if cat else None, reviewed=True,
                     notes=notes, dedupe_key=new_key())
    if acc.is_card:
        cards.place(db, tx, acc)
    db.add(tx)
    db.flush()
    return [tx]


def transfer(db: Session, src: Account, dst: Account, amount, d: date, desc: str, paid: bool, today: date,
             notes: str | None = None) -> str:
    if paid and d > today:
        raise Invalid("Transferência com data futura fica agendada: desmarque “pago”")
    tid = str(uuid.uuid4())
    for acc, signed in ((src, -_amount(amount)), (dst, _amount(amount))):
        db.add(Transaction(kind="transferencia", account_id=acc.id, date=d, paid_at=d if paid else None, amount=signed,
                           description=desc[:255], merchant=merchant_key(desc), transfer_id=tid, reviewed=True,
                           notes=notes, dedupe_key=new_key()))
    db.flush()
    return tid


def _sides(db: Session, tx: Transaction) -> list[Transaction]:
    if not tx.transfer_id:
        return [tx]
    return list(db.scalars(select(Transaction).where(Transaction.transfer_id == tx.transfer_id).order_by(Transaction.amount)))


# ---------------------------------------------------------------- editar
def _apply(db: Session, tx: Transaction, changes: dict, today: date, invoices: cards.Invoices) -> None:
    was_card = tx.invoice_id is not None
    old_date = tx.date
    for field, value in changes.items():
        setattr(tx, field, value)
    acc = db.get(Account, tx.account_id)
    if acc.is_card:
        cards.place(db, tx, acc, invoices)
        return
    tx.invoice_id = None
    if was_card and tx.paid_at is not None and tx.date > today:
        tx.paid_at = None
    if "date" in changes and tx.paid_at == old_date and tx.date != old_date:
        if tx.date > today:
            raise Invalid("Lançamento pago não pode ficar com data futura: desmarque “pago” antes")
        tx.paid_at = tx.date


def update(db: Session, tid: int, data: dict, today: date, scope_: str = "one") -> Transaction:
    """Edita o lançamento. Em recorrência/parcelamento, scope = one (só este), next (este e os próximos) ou all (todos)."""
    if scope_ not in SCOPES:
        raise Invalid("Escopo inválido")
    tx = get(db, tid)
    if tx.transfer_id or data.get("kind") == "transferencia":
        return _update_transfer(db, tx, data, today)

    changes: dict = {}
    kind = data.get("kind") or tx.kind
    if kind != tx.kind:
        if tx.series_id and scope_ != "one":
            raise Invalid("Mude o tipo só deste lançamento")
        changes["kind"] = kind
    if "description" in data:
        desc = (data["description"] or "").strip()[:255]
        if not desc:
            raise Invalid("Informe a descrição")
        changes["description"] = desc
        if tx.import_id is None:
            changes["merchant"] = merchant_key(desc)
    if "notes" in data:
        changes["notes"] = (data["notes"] or "").strip() or None
    cat_changed = False
    if "category_id" in data:
        cat = _category(db, data["category_id"], kind)
        if (cat.id if cat else None) != tx.category_id:
            changes["category_id"], cat_changed = (cat.id if cat else None), True
            changes["categorized_by"], changes["confidence"] = ("manual" if cat else None), None
    elif "kind" in changes and tx.category_id is not None:
        changes["category_id"] = None
    if "amount" in data:
        value = _amount(data["amount"])
        estorno = tx.kind == kind and tx.amount > 0 and kind == "despesa" or tx.kind == kind and tx.amount < 0 and kind == "receita"
        changes["amount"] = -series.signed(kind, value) if estorno else series.signed(kind, value)
    elif "kind" in changes:
        changes["amount"] = -D(tx.amount)
    if "account_id" in data and data["account_id"] != tx.account_id:
        changes["account_id"] = _account(db, data["account_id"]).id
    if "date" in data and data["date"] and data["date"] != tx.date:
        changes["date"] = data["date"]
    if "due_date" in data:
        changes["due_date"] = data["due_date"]
    changes["reviewed"] = True

    invoices = cards.Invoices(db)
    if scope_ == "one" or tx.series_id is None:
        _apply(db, tx, changes, today, invoices)
    else:
        s = db.get(Series, tx.series_id)
        new_date = changes.pop("date", None)
        old_date = tx.date
        own = {"due_date"}
        for t in series.occurrences(db, s, tx.date if scope_ == "next" else None):
            c = {k: v for k, v in changes.items() if t.id == tx.id or k not in own}
            editable = t.id == tx.id or t.paid_at is None or (t.invoice_id is not None and t.date > today)
            if not editable:
                for field in ("amount", "account_id"):
                    c.pop(field, None)
            if new_date and editable:
                c["date"] = new_date if t.id == tx.id else series.shifted(t, s, new_date, old_date)
            _apply(db, t, c, today, invoices)
        series.retemplate(s, changes, new_date, old_date)

    if "paid" in data or "paid_at" in data:
        _set_paid(db, tx, data.get("paid", True), data.get("paid_at"), today)
    if cat_changed and tx.import_id is not None:
        categorize.learn(db, tx, db.get(Category, tx.category_id) if tx.category_id else None)
    db.flush()
    return tx


def _set_paid(db: Session, tx: Transaction, paid: bool, paid_at: date | None, today: date) -> None:
    acc = db.get(Account, tx.account_id)
    if acc.is_card and not tx.transfer_id:
        return  # no cartão a compra vale na data
    if not paid:
        for t in _sides(db, tx):
            t.paid_at = None
        return
    p = paid_at or tx.paid_at or today
    if p > today:
        raise Invalid("A data do pagamento não pode ser futura")
    for t in _sides(db, tx):
        t.paid_at = p


def pay(db: Session, tid: int, today: date, paid_at: date | None = None, amount=None) -> Transaction:
    """Marca como pago/recebido (a transferência inteira, se for uma). Pode corrigir o valor."""
    tx = get(db, tid)
    if amount is not None:
        value = _amount(amount)
        for t in _sides(db, tx):
            t.amount = value if t.amount > 0 else -value
    _set_paid(db, tx, True, paid_at or today, today)
    db.flush()
    return tx


def _update_transfer(db: Session, tx: Transaction, data: dict, today: date) -> Transaction:
    kind = data.get("kind") or tx.kind
    if kind != "transferencia":  # deixa de ser transferência
        _unlink(db, tx)
        tx.kind = kind
        if tx.amount < 0 and kind == "receita" or tx.amount > 0 and kind == "despesa":
            tx.amount = -tx.amount
        return update(db, tx.id, {k: v for k, v in data.items() if k != "kind"}, today)
    if not tx.transfer_id:  # lançamento comum que passa a ser transferência
        return link(db, tx, data.get("to_account_id"), today)

    sides = _sides(db, tx)
    if "amount" in data:
        value = _amount(data["amount"])
        for t in sides:
            t.amount = value if t.amount > 0 else -value
    for field in ("description", "notes"):
        if field in data:
            v = (data[field] or "").strip() or None
            if field == "description" and not v:
                raise Invalid("Informe a descrição")
            for t in sides:
                setattr(t, field, v[:255] if v and field == "description" else v)
    if data.get("date") and data["date"] != tx.date:
        for t in sides:
            if t.paid_at == t.date:
                if data["date"] > today:
                    raise Invalid("Transferência feita não pode ficar com data futura")
                t.paid_at = data["date"]
            t.date = data["date"]
    out = next((t for t in sides if t.amount < 0), None)
    inc = next((t for t in sides if t.amount > 0), None)
    for side, key in ((out, "account_id"), (inc, "to_account_id")):
        if side is not None and data.get(key) and data[key] != side.account_id:
            acc = _account(db, data[key])
            if acc.is_card and side is out:
                raise Invalid("Transferência sai de uma conta, não do cartão")
            side.account_id = acc.id
            side.invoice_id = cards.Invoices(db).to_pay(acc, side.date).id if acc.is_card else None
    if out is not None and inc is not None and out.account_id == inc.account_id:
        raise Invalid("Escolha contas diferentes")
    if "invoice_id" in data and inc is not None and data["invoice_id"]:
        inv = cards.get_invoice(db, data["invoice_id"])
        if inv.account_id != inc.account_id:
            raise Invalid("A fatura não é deste cartão")
        inc.invoice_id = inv.id
    if "paid" in data or "paid_at" in data:
        _set_paid(db, tx, data.get("paid", True), data.get("paid_at"), today)
    db.flush()
    return tx


def _unlink(db: Session, tx: Transaction) -> None:
    """Desfaz a transferência: o outro lado criado automaticamente some; o importado vira lançamento comum."""
    for t in _sides(db, tx):
        if t.id == tx.id:
            continue
        if t.import_id is None and (t.dedupe_key.startswith("cp-") or t.dedupe_key.startswith("man-")):
            db.delete(t)
        else:
            t.transfer_id, t.invoice_id = None, None
            t.kind = "receita" if t.amount > 0 else "despesa"
    tx.transfer_id, tx.invoice_id, tx.category_id = None, None, None
    db.flush()


def link(db: Session, tx: Transaction, to_account_id: int | None, today: date) -> Transaction:
    """Marca um lançamento como transferência entre contas próprias. Com a outra conta, acha o outro lado
    (valor oposto, data próxima) ou o cria; sem ela, fica só este lado (ex.: aplicação em conta não cadastrada)."""
    if tx.series_id:
        raise Invalid("Lançamento de recorrência/parcelamento não vira transferência")
    tx.kind, tx.category_id, tx.categorized_by, tx.confidence, tx.reviewed = "transferencia", None, "manual", None, True
    tx.transfer_id = tx.transfer_id or str(uuid.uuid4())
    if to_account_id is None:
        db.flush()
        return tx
    other = _account(db, to_account_id, "a outra conta")
    if other.id == tx.account_id:
        raise Invalid("Escolha a outra conta da transferência")
    me = db.get(Account, tx.account_id)
    if me.is_card and other.is_card:
        raise Invalid("Transferência entre dois cartões não existe")
    match = _counterpart(db, tx, [other.id])
    if match is not None:
        match.kind, match.category_id, match.transfer_id, match.reviewed = "transferencia", None, tx.transfer_id, True
        side = match
    else:
        side = Transaction(kind="transferencia", account_id=other.id, date=tx.date, paid_at=tx.paid_at, amount=-tx.amount,
                           description=tx.description, merchant=tx.merchant, transfer_id=tx.transfer_id, reviewed=True,
                           dedupe_key=f"cp-{uuid.uuid4().hex}")
        db.add(side)
    for t, acc in ((tx, me), (side, other)):
        if acc.is_card:
            t.invoice_id = t.invoice_id or cards.Invoices(db).to_pay(acc, t.date).id
            t.paid_at = t.paid_at or (t.date if t.date <= today else None)
    db.flush()
    return tx


def _counterpart(db: Session, tx: Transaction, account_ids: list[int]) -> Transaction | None:
    """Outro lado de uma transferência: valor oposto, data próxima, ainda sem par."""
    window = (tx.date - timedelta(days=PAIR_DAYS), tx.date + timedelta(days=PAIR_DAYS))
    singles = select(Transaction.transfer_id).where(Transaction.transfer_id.is_not(None)).group_by(
        Transaction.transfer_id).having(func.count() == 1)
    cands = db.scalars(select(Transaction).where(
        Transaction.account_id.in_(account_ids), Transaction.amount == -D(tx.amount), Transaction.id != tx.id,
        Transaction.date.between(*window), Transaction.series_id.is_(None),
        or_(Transaction.transfer_id.is_(None) & (Transaction.reviewed.is_(False) | (Transaction.kind == "transferencia")),
            Transaction.transfer_id.in_(singles)))).all()
    return min(cands, key=lambda t: abs((t.date - tx.date).days), default=None)


def pair_transfers(db: Session, txs: list[Transaction], today: date) -> int:
    """Liga os dois lados das transferências entre contas próprias (importadas de extratos diferentes).

    Pagamento de fatura achado só na conta: se dá para saber o cartão (conta de pagamento dele, ou um cartão só),
    cria o lado do cartão, ligado à fatura que estava a pagar."""
    accounts = {a.id: a for a in db.scalars(select(Account))}
    cards_ = [a for a in accounts.values() if a.is_card and a.active]
    n = 0
    for tx in txs:
        if tx.kind != "transferencia" or (tx.transfer_id and len(_sides(db, tx)) > 1):
            continue
        others = [aid for aid, a in accounts.items() if aid != tx.account_id and a.active]
        match = _counterpart(db, tx, others)
        if match is not None:
            tid = match.transfer_id or tx.transfer_id or str(uuid.uuid4())
            for t in (tx, match):
                t.kind, t.category_id, t.transfer_id = "transferencia", None, tid
                acc = accounts[t.account_id]
                if acc.is_card and t.amount > 0 and t.invoice_id is None:
                    inv = cards.Invoices(db).to_pay(acc, t.date, fallback=False)
                    t.invoice_id = inv.id if inv else None
            n += 1
            continue
        tx.transfer_id = tx.transfer_id or str(uuid.uuid4())
        me = accounts[tx.account_id]
        if me.is_card and tx.amount > 0 and tx.invoice_id is None:
            inv = cards.Invoices(db).to_pay(me, tx.date, fallback=False)
            tx.invoice_id = inv.id if inv else None
        elif not me.is_card and tx.amount < 0 and "FATURA" in (tx.merchant + " " + tx.description.upper()):
            mine = [c for c in cards_ if c.payment_account_id == me.id] or (cards_ if len(cards_) == 1 else [])
            if len(mine) == 1:
                link(db, tx, mine[0].id, today)
                n += 1
    db.flush()
    return n


# ---------------------------------------------------------------- excluir
def delete(db: Session, tid: int, today: date, scope_: str = "one") -> int:
    if scope_ not in SCOPES:
        raise Invalid("Escopo inválido")
    tx = get(db, tid)
    if tx.transfer_id:
        sides = _sides(db, tx)
        for t in sides:
            db.delete(t)
        db.flush()
        return len(sides)
    if tx.series_id and scope_ != "one":
        s = db.get(Series, tx.series_id)
        if scope_ == "next":
            return series.stop(db, s, tx.date)
        gone = series.occurrences(db, s)
        for t in gone:
            db.delete(t)
        db.delete(s)
        db.flush()
        return len(gone)
    db.delete(tx)
    db.flush()
    return 1


def bulk_delete(db: Session, ids: list[int], today: date) -> int:
    """Exclui os lançamentos escolhidos, cada um só ele (a série continua); os dois lados de uma transferência saem juntos."""
    removed = 0
    for tid in dict.fromkeys(ids):
        if db.get(Transaction, tid) is not None:  # o outro lado de uma transferência já pode ter saído
            removed += delete(db, tid, today, "one")
    return removed


def bulk_category(db: Session, ids: list[int], category_id: int | None) -> int:
    cat = db.get(Category, category_id) if category_id is not None else None
    if category_id is not None and cat is None:
        raise Invalid("Categoria não encontrada")
    n = 0
    for tx in db.scalars(select(Transaction).where(Transaction.id.in_(ids))):
        if tx.transfer_id:
            continue
        categorize.learn(db, tx, cat, similar=False)
        n += 1
    db.flush()
    return n


# ---------------------------------------------------------------- busca
def query(db: Session, f: dict, today: date) -> Select:
    q = select(Transaction)
    if f.get("start"):
        q = q.where(Transaction.date >= f["start"])
    if f.get("end"):
        q = q.where(Transaction.date <= f["end"])
    if f.get("account_id"):
        q = q.where(Transaction.account_id == f["account_id"])
    ids = scope.account_ids(db, f.get("person"))
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    if f.get("kind"):
        q = q.where(Transaction.kind == f["kind"])
    if f.get("category_id") is not None:
        if f["category_id"] == 0:
            q = q.where(Transaction.category_id.is_(None), Transaction.kind != "transferencia")
        else:
            q = q.where(Transaction.category_id.in_(scope.with_children(scope.categories(db), f["category_id"])))
    st = f.get("status")
    if st == "pago":
        q = q.where(Transaction.paid_at.is_not(None))
    elif st in ("pendente", "atrasado"):
        q = q.where(Transaction.paid_at.is_(None))
        due = func.coalesce(Transaction.due_date, Transaction.date)
        q = q.where(due < today) if st == "atrasado" else q
    if f.get("q"):
        like = f"%{f['q'].strip()}%"
        q = q.where(or_(Transaction.description.ilike(like), Transaction.notes.ilike(like)))
    if f.get("review"):
        q = q.where(Transaction.kind != "transferencia", Transaction.reviewed.is_(False),
                    or_(Transaction.category_id.is_(None), Transaction.categorized_by == "ia"))
    if f.get("ids"):
        q = q.where(Transaction.id.in_(f["ids"]))
    for key in ("series_id", "invoice_id", "import_id"):
        if f.get(key):
            q = q.where(getattr(Transaction, key) == f[key])
    return q


def search(db: Session, f: dict, today: date, limit: int = 500, offset: int = 0) -> dict:
    q = query(db, f, today)
    sub = q.subquery()
    agg = db.execute(select(
        func.count(),
        func.coalesce(func.sum(case((sub.c.kind == "receita", sub.c.amount), else_=0)), 0),
        func.coalesce(func.sum(case((sub.c.kind == "despesa", sub.c.amount), else_=0)), 0),
        func.coalesce(func.sum(case((and_(sub.c.kind != "transferencia", sub.c.paid_at.is_(None)), sub.c.amount), else_=0)), 0),
    )).one()
    txs = list(db.scalars(q.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(limit).offset(offset)))
    income, expenses = D(agg[1]), -D(agg[2])
    return {"items": out_many(db, txs, today), "count": agg[0],
            "totals": {"receitas": income, "despesas": expenses, "resultado": income - expenses, "pendente": D(agg[3])}}


def out_many(db: Session, txs: list[Transaction], today: date) -> list[dict]:
    if not txs:
        return []
    accounts = {a.id: a for a in db.scalars(select(Account))}
    cats = scope.categories(db)
    tids = {t.transfer_id for t in txs if t.transfer_id}
    other: dict[tuple[str, int], int] = {}
    if tids:
        for tid_, tx_id, acc_id in db.execute(select(Transaction.transfer_id, Transaction.id, Transaction.account_id)
                                              .where(Transaction.transfer_id.in_(tids))):
            for t in txs:
                if t.transfer_id == tid_ and t.id != tx_id:
                    other[(tid_, t.id)] = acc_id
    inv_ids = {t.invoice_id for t in txs if t.invoice_id}
    invs = {i.id: i for i in db.scalars(select(Invoice).where(Invoice.id.in_(inv_ids)))} if inv_ids else {}
    sids = {t.series_id for t in txs if t.series_id}
    kinds = dict(db.execute(select(Series.id, Series.kind).where(Series.id.in_(sids))).all()) if sids else {}
    out = []
    for t in txs:
        c = cats.get(t.category_id)
        parent = cats.get(c.parent_id) if c and c.parent_id else None
        oid = other.get((t.transfer_id, t.id)) if t.transfer_id else None
        inv = invs.get(t.invoice_id)
        out.append({
            "id": t.id, "kind": t.kind, "date": t.date, "due_date": t.due_date, "paid_at": t.paid_at, "status": status(t, today),
            "amount": D(t.amount), "description": t.description, "notes": t.notes,
            "account_id": t.account_id, "account": accounts[t.account_id].name if t.account_id in accounts else None,
            "category_id": t.category_id, "category": c.name if c else None, "parent": parent.name if parent else None,
            "transfer_id": t.transfer_id, "other_account_id": oid,
            "other_account": accounts[oid].name if oid in accounts else None,
            "invoice_id": t.invoice_id, "invoice_month": inv.month if inv else None,
            "series_id": t.series_id, "series_kind": kinds.get(t.series_id),
            "installment_n": t.installment_n, "installment_total": t.installment_total,
            "categorized_by": t.categorized_by, "confidence": t.confidence, "reviewed": t.reviewed, "import_id": t.import_id,
        })
    return out
