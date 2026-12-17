"""Importação de extratos e faturas (OFX e CSV): conta, duplicidade, conciliação, parcelas, categorias, transferências
e saldo. Os dois formatos passam pelo mesmo caminho depois de lidos; o CSV não identifica a conta, então ela é
escolhida na tela.

Conciliação: uma linha do extrato que corresponde a um lançamento já existente na conta (conta prevista que estava
pendente, parcela gerada, lançamento feito à mão, pagamento de fatura agendado) não vira um lançamento novo:
o existente é marcado como pago com os dados do banco. Assim nada fica em dobro."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid, NotFound
from ..core.money import D
from ..integrations import ai
from ..integrations.csvstatement import CSVError, columns_from, parse_csv
from ..integrations.ofx import OFXError, parse_ofx
from ..integrations.text import merchant_key, parse_installment
from ..models import Account, Category, ImportBatch, Series, Transaction
from . import cards, categorize, ledger, series

WINDOW_EXACT = 7  # dias entre o previsto e o extrato, mesmo valor
WINDOW_CATEGORY = 10  # mesma categoria, valor parecido (conta de luz que veio diferente do previsto)
TOLERANCE = Decimal("0.25")
_INSTALLMENT_TEXT = re.compile(r"\s*\(?\b(?:PARC(?:ELA)?\.?\s*)?\d{1,2}\s*(?:/|DE)\s*\d{1,2}\)?\s*$", re.IGNORECASE)


def find_or_create_account(db: Session, st, account_id: int | None, owner_id: int | None) -> tuple[Account, bool]:
    if account_id is not None:
        acc = db.get(Account, account_id)
        if acc is None:
            raise Invalid("Conta não encontrada")
        if acc.is_card != st.is_card:
            raise Invalid("O arquivo é de " + ("cartão" if st.is_card else "conta") + ", mas a conta escolhida não")
        if st.acct_id and not acc.acct_id:  # passa a reconhecer a conta pelo OFX
            acc.acct_id, acc.bank_id = st.acct_id, st.bank_id
        return acc, False
    if st.acct_id:
        q = select(Account).where(Account.acct_id == st.acct_id)
        if st.bank_id:
            q = q.where((Account.bank_id == st.bank_id) | (Account.bank_id.is_(None)))
        acc = db.scalar(q)
        if acc:
            return acc, False
    kind = "cartao" if st.is_card else ("poupanca" if (st.acct_type or "").upper() == "SAVINGS" else "corrente")
    tail = (st.acct_id or "")[-4:]
    name = f"{'Cartão' if st.is_card else 'Conta'} {st.org or st.bank_id or ''} {tail}".replace("  ", " ").strip()
    acc = Account(name=name[:120], institution=st.org, kind=kind, owner_id=owner_id, bank_id=st.bank_id, acct_id=st.acct_id)
    if st.is_card:  # o fim do período da fatura costuma ser o fechamento; confira depois em Contas
        acc.closing_day = st.end.day if st.end else 1
        acc.due_day = (acc.closing_day + 7 - 1) % 28 + 1
    db.add(acc)
    db.flush()
    return acc, True


def _candidates(db: Session, acc: Account, start: date, end: date) -> list[Transaction]:
    """Lançamentos da conta ainda não vindos de extrato, no período do arquivo (com folga)."""
    return list(db.scalars(select(Transaction).where(
        Transaction.account_id == acc.id, Transaction.import_id.is_(None),
        func.coalesce(Transaction.due_date, Transaction.date) >= start - timedelta(days=WINDOW_CATEGORY + 31),
        Transaction.date <= end + timedelta(days=WINDOW_CATEGORY + 31))))


def _match(row, cands: list[Transaction], used: set[int], category_id: int | None, is_card: bool) -> Transaction | None:
    amount = D(row.amount)
    n, total = parse_installment(row.description, is_card=is_card)
    best, best_key = None, None
    for t in cands:
        if t.id in used or (t.amount > 0) != (amount > 0):
            continue
        anchor = t.due_date or t.date
        days = abs((anchor - row.date).days)
        diff = abs(D(t.amount) - amount)
        if n and t.installment_n == n and t.installment_total == total and diff <= Decimal("0.05") and days <= 45:
            key = (0, diff, days)  # parcela do cartão já lançada
        elif diff <= Decimal("0.01") and days <= WINDOW_EXACT:
            key = (1, diff, days)
        elif (t.paid_at is None and category_id and t.category_id == category_id and days <= WINDOW_CATEGORY
              and diff <= abs(D(t.amount)) * TOLERANCE):
            key = (2, diff, days)
        else:
            continue
        if best_key is None or key < best_key:
            best, best_key = t, key
    return best


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def strip_installment(desc: str) -> str:
    return _INSTALLMENT_TEXT.sub("", desc).strip() or desc


def _installment_series(db: Session, acc: Account, tx: Transaction, today: date, batch: ImportBatch,
                        invoices: cards.Invoices) -> None:
    """Compra parcelada vista na fatura: liga à série dela ou cria a série com as parcelas que ainda vão cair."""
    n, total = tx.installment_n, tx.installment_total
    existing = db.scalars(select(Series).where(Series.account_id == acc.id, Series.kind == "parcelado",
                                               Series.count == total, Series.amount == abs(D(tx.amount)))).all()
    for s in existing:
        if merchant_key(s.description) == tx.merchant:
            tx.series_id = s.id
            return
    start = dates.shift_months(tx.date, -(n - 1))
    s = Series(kind="parcelado", tx_kind=tx.kind, account_id=acc.id, category_id=tx.category_id,
               description=strip_installment(tx.description)[:255], amount=abs(D(tx.amount)), frequency="mensal",
               day=tx.date.day, start_date=start, count=total, generated_until=tx.date, import_id=batch.id)
    db.add(s)
    db.flush()
    tx.series_id = s.id
    if n < total:
        series.generate(db, s, today, start_k=n, invoices=invoices)


def import_ofx(db: Session, content: bytes, filename: str, today: date, account_id: int | None = None,
               owner_id: int | None = None, ai_client=None) -> dict:
    try:
        st = parse_ofx(content)
    except OFXError as exc:
        raise Invalid(str(exc)) from exc
    if not st.transactions:
        raise Invalid("O arquivo não tem lançamentos")
    acc, created = find_or_create_account(db, st, account_id, owner_id)
    start = st.start or min(t.date for t in st.transactions)
    end = st.end or max(t.date for t in st.transactions)
    return _import(db, "ofx", filename, acc, created, st.transactions, start, end, st.balance, st.balance_date, today,
                   ai_client)


def _csv_account(db: Session, account_id: int | None) -> Account:
    if account_id is None:
        raise Invalid("Escolha a conta do extrato (o CSV não diz de qual conta é)")
    acc = db.get(Account, account_id)
    if acc is None:
        raise Invalid("Conta não encontrada")
    return acc


def _read_csv(content: bytes, columns: dict | None, invert: bool):
    try:
        st = parse_csv(content, columns_from(columns))
    except CSVError as exc:
        raise Invalid(str(exc)) from exc
    if invert:
        for t in st.transactions:
            t.amount = -t.amount
    return st


def preview_csv(db: Session, content: bytes, account_id: int | None = None, columns: dict | None = None,
                invert: bool | None = None) -> dict:
    """O que foi entendido do arquivo, para conferir antes de importar: colunas, primeiras linhas, período e saldo.
    Sem `invert`, sugere inverter os sinais quando a conta é cartão e o arquivo traz as compras positivas."""
    acc = db.get(Account, account_id) if account_id is not None else None
    st = _read_csv(content, columns, False)
    suggest = bool(acc and acc.is_card and st.mostly_positive)
    inv = suggest if invert is None else invert
    sign = -1 if inv else 1
    return {
        "delimiter": st.delimiter, "has_header": st.has_header, "headers": st.headers, "columns": st.columns.as_dict(),
        "decimal": st.decimal, "total": len(st.transactions), "skipped": st.skipped, "start": st.start, "end": st.end,
        "balance": st.balance, "balance_date": st.balance_date, "suggest_invert": suggest, "invert": inv,
        "entradas": round(sum(t.amount * sign for t in st.transactions if t.amount * sign > 0), 2),
        "saidas": round(-sum(t.amount * sign for t in st.transactions if t.amount * sign < 0), 2),
        "rows": [{"date": t.date, "description": t.description, "amount": round(t.amount * sign, 2)} for t in st.transactions[:8]],
    }


def import_csv(db: Session, content: bytes, filename: str, today: date, account_id: int | None,
               columns: dict | None = None, invert: bool = False, use_balance: bool = True, ai_client=None) -> dict:
    acc = _csv_account(db, account_id)
    st = _read_csv(content, columns, invert)
    balance = st.balance if use_balance and not acc.is_card else None
    return _import(db, "csv", filename, acc, False, st.transactions, st.start, st.end, balance,
                   st.balance_date if balance is not None else None, today, ai_client)


def _import(db: Session, kind: str, filename: str, acc: Account, created: bool, rows: list, start: date, end: date,
            balance, balance_date: date | None, today: date, ai_client=None) -> dict:
    """Grava as linhas lidas do arquivo (data, valor, descrição, chave): conciliação, repetidos, regras, IA, faturas,
    parcelas, transferências e o saldo informado pelo banco."""
    st = SimpleNamespace(transactions=rows, balance=balance, balance_date=balance_date)
    existing = set(db.scalars(select(Transaction.dedupe_key).where(Transaction.account_id == acc.id)))
    batch = ImportBatch(kind=kind, account_id=acc.id, filename=filename[:255], period_start=start, period_end=end,
                        total=len(st.transactions), balance=D(st.balance) if st.balance is not None else None,
                        balance_date=st.balance_date)
    db.add(batch)
    db.flush()

    rules = categorize.load_rules(db)
    cats = {c.id: c for c in db.scalars(select(Category))}
    cands = _candidates(db, acc, start, end)
    used: set[int] = set()
    invoices = cards.Invoices(db)
    new: list[Transaction] = []
    before: list[dict] = []
    matched = 0
    for row in st.transactions:
        if row.dedupe_key in existing:
            continue
        existing.add(row.dedupe_key)
        merchant = merchant_key(row.description)
        rule = rules.match(merchant, row.description)
        hit = _match(row, cands, used, rule.category_id if rule and not rule.transfer else None, acc.is_card)
        if hit is not None:
            used.add(hit.id)
            before.append({"id": hit.id, "dedupe_key": hit.dedupe_key, "paid_at": _iso(hit.paid_at), "date": _iso(hit.date),
                           "amount": str(hit.amount), "merchant": hit.merchant, "invoice_id": hit.invoice_id})
            hit.dedupe_key, hit.import_id, hit.merchant, hit.amount = row.dedupe_key, batch.id, merchant, D(row.amount)
            if acc.is_card:
                if hit.transfer_id is None:
                    hit.date = hit.date if hit.installment_n else row.date
                    cards.place(db, hit, acc, invoices)
                hit.paid_at = hit.paid_at or row.date
            else:
                hit.paid_at = row.date
            matched += 1
            continue
        amount = D(row.amount)
        n, total = parse_installment(row.description, is_card=acc.is_card)
        tx = Transaction(kind="receita" if amount > 0 else "despesa", account_id=acc.id, date=row.date, paid_at=row.date,
                         amount=amount, description=row.description, merchant=merchant, installment_n=n,
                         installment_total=total, dedupe_key=row.dedupe_key, import_id=batch.id)
        db.add(tx)
        new.append(tx)
    db.flush()

    batch.new, batch.duplicates = len(new), len(st.transactions) - len(new) - matched
    batch.matched = json.dumps(before) if before else None
    batch.by_rule = categorize.apply_rules(db, new, rules, cats)
    batch.by_ai = categorize.apply_ai(db, new, client=ai_client)
    batch.uncategorized = sum(1 for t in new if t.category_id is None and t.kind != "transferencia")
    for tx in new:
        if acc.is_card and tx.kind != "transferencia":
            cards.place(db, tx, acc, invoices)
    db.flush()
    if acc.is_card:
        for tx in new:
            if tx.installment_n and tx.kind != "transferencia":
                _installment_series(db, acc, tx, today, batch, invoices)
    transfers = ledger.pair_transfers(db, [t for t in new if t.kind == "transferencia"], today)
    if acc.is_card:  # pagamento que estava sem fatura (anterior ao histórico): a fatura dele pode ter chegado agora
        db.flush()
        for t in db.scalars(select(Transaction).where(Transaction.account_id == acc.id, Transaction.kind == "transferencia",
                                                      Transaction.amount > 0, Transaction.invoice_id.is_(None))):
            inv = invoices.to_pay(acc, t.date, fallback=False)
            t.invoice_id = inv.id if inv else None

    # conta corrente/poupança: alinha o saldo ao informado pelo banco na data do extrato
    adjusted = None
    if not acc.is_card and st.balance is not None and st.balance_date is not None:
        db.flush()
        moved = db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.account_id == acc.id, Transaction.paid_at.is_not(None), Transaction.paid_at <= st.balance_date))
        new_opening = D(st.balance) - D(moved)
        if new_opening != D(acc.opening_balance):
            adjusted = {"before": D(acc.opening_balance), "after": new_opening}
            acc.opening_balance = new_opening
    db.flush()
    return {
        "import_id": batch.id, "account": {"id": acc.id, "name": acc.name, "kind": acc.kind, "created": created},
        "period": [start, end], "total": batch.total, "new": batch.new, "matched": matched, "duplicates": batch.duplicates,
        "by_rule": batch.by_rule, "by_ai": batch.by_ai, "uncategorized": batch.uncategorized, "transfers": transfers,
        "balance": batch.balance, "opening_adjusted": adjusted, "ai_enabled": ai_client is not None or ai.available(),
        "check_card_days": created and acc.is_card,
    }


def batches(db: Session) -> list[dict]:
    accs = {a.id: a.name for a in db.scalars(select(Account))}
    return [{"id": b.id, "kind": b.kind, "account_id": b.account_id, "account": accs.get(b.account_id), "filename": b.filename,
             "created_at": b.created_at, "period_start": b.period_start, "period_end": b.period_end, "total": b.total,
             "new": b.new, "duplicates": b.duplicates, "by_rule": b.by_rule, "by_ai": b.by_ai, "uncategorized": b.uncategorized,
             "balance": b.balance, "balance_date": b.balance_date}
            for b in db.scalars(select(ImportBatch).order_by(ImportBatch.id.desc()))]


def undo(db: Session, batch_id: int) -> dict:
    """Desfaz a importação: apaga o que ela criou; o que ela conciliou volta a ser como era (sem o vínculo com o banco)."""
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise NotFound("Importação não encontrada")
    removed = 0
    for s in db.scalars(select(Series).where(Series.import_id == b.id)):
        for t in series.occurrences(db, s):
            if t.import_id in (None, b.id):
                db.delete(t)
                removed += 1
            else:
                t.series_id = None
        db.delete(s)
    db.flush()
    restored = 0
    for prev in json.loads(b.matched or "[]"):
        t = db.get(Transaction, prev["id"])
        if t is None or t.import_id != b.id:
            continue
        t.import_id, t.dedupe_key, t.merchant, t.invoice_id = None, prev["dedupe_key"], prev["merchant"], prev["invoice_id"]
        t.amount, t.date = D(prev["amount"]), date.fromisoformat(prev["date"])
        t.paid_at = date.fromisoformat(prev["paid_at"]) if prev["paid_at"] else None
        restored += 1
    db.flush()
    for t in db.scalars(select(Transaction).where(Transaction.import_id == b.id)):
        if t.transfer_id:
            for other in db.scalars(select(Transaction).where(Transaction.transfer_id == t.transfer_id,
                                                             Transaction.id != t.id)):
                if other.dedupe_key.startswith("cp-"):
                    db.delete(other)
                else:
                    other.transfer_id, other.invoice_id = None, None
        db.delete(t)
        removed += 1
    db.delete(b)
    db.flush()
    return {"removed": removed, "restored": restored}
