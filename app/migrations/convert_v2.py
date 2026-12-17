"""Conversão dos dados da versão anterior para o livro-caixa único (usada pela migração 0002_ledger).

Regras (docs/02-proposta.md, seção 6):
- lançamentos antigos ficam pagos na própria data; os das categorias de transferência viram transferências (os dois
  lados ligados quando a contrapartida é encontrada); os de cartão ganham a fatura; parcelas de cartão do extrato
  geram as parcelas futuras;
- previstos viram recorrências e lançamentos: futuros e atrasados pendentes, pulados não criados, mês e valor
  alterados respeitados; pago reconhecido pelo extrato = o próprio lançamento do extrato; pago à mão = lançamento
  pago, com o saldo inicial da conta compensado (o saldo atual não muda);
- dívidas viram empréstimos com as parcelas futuras pendentes;
- ações ligadas do Cockpit são aplicadas (somar/substituir viram lançamentos; quitação vira quitação programada);
- grupos de categoria viram categorias-pai.
Ao final, confere o saldo de cada conta (tem de ser igual ao de antes) e devolve o relatório.

Código congelado: não usa app.models (só funções puras de datas/dinheiro/texto)."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa

from app.core import dates as dt
from app.core.money import ZERO, D
from app.integrations.text import merchant_key, normalize_description

from . import legacy as L

LIQUID = ("corrente", "poupanca", "dinheiro")


def _t(_table: str, **cols) -> sa.TableClause:
    return sa.table(_table, *[sa.column(k, v) for k, v in cols.items()])


TX = _t("fin_transactions", id=sa.Integer, kind=sa.String, account_id=sa.Integer, date=sa.Date, due_date=sa.Date,
        paid_at=sa.Date, amount=sa.Numeric(14, 2), description=sa.String, merchant=sa.String, category_id=sa.Integer,
        categorized_by=sa.String, confidence=sa.Float, reviewed=sa.Boolean, transfer_id=sa.String, invoice_id=sa.Integer,
        series_id=sa.Integer, installment_n=sa.Integer, installment_total=sa.Integer, dedupe_key=sa.String,
        import_id=sa.Integer, notes=sa.Text)
CAT = _t("fin_categories", id=sa.Integer, name=sa.String, group=sa.String, type=sa.String, parent_id=sa.Integer,
         sort_order=sa.Integer, active=sa.Boolean)
ACC = _t("fin_accounts", id=sa.Integer, name=sa.String, kind=sa.String, owner_id=sa.Integer, opening_balance=sa.Numeric(14, 2),
         closing_day=sa.Integer, due_day=sa.Integer, active=sa.Boolean)
INV = _t("fin_invoices", id=sa.Integer, account_id=sa.Integer, month=sa.Date, closing_date=sa.Date, due_date=sa.Date)
SER = _t("fin_series", id=sa.Integer, kind=sa.String, tx_kind=sa.String, account_id=sa.Integer, category_id=sa.Integer,
         description=sa.String, amount=sa.Numeric(14, 2), frequency=sa.String, day=sa.Integer, start_date=sa.Date,
         end_date=sa.Date, count=sa.Integer, generated_until=sa.Date, notes=sa.Text)
LOAN = _t("fin_loans", id=sa.Integer, series_id=sa.Integer, loan_kind=sa.String, creditor=sa.String, monthly_rate=sa.Float,
          informed_balance=sa.Numeric(14, 2), notes=sa.Text)
RULE = _t("fin_rules", id=sa.Integer, category_id=sa.Integer, transfer=sa.Boolean)
BUDGET = _t("fin_budgets", id=sa.Integer, category_id=sa.Integer)


def _norm(s: str | None) -> str:
    return normalize_description(s or "")


def _gen_key() -> str:
    return "gen-" + uuid.uuid4().hex


class Converter:
    def __init__(self, bind, today: date):
        self.bind = bind
        self.today = today
        self.current = dt.month_start(today)
        self.notes: list[str] = []
        self.counts: dict[str, int] = defaultdict(int)

    # ------------------------------------------------------------------ utilidades
    def rows(self, stmt) -> list:
        return list(self.bind.execute(stmt))

    def insert(self, table, **values) -> int:
        return self.bind.execute(sa.insert(table).values(**values).returning(table.c.id)).scalar_one()

    def add_tx(self, **v) -> int:
        base = dict(categorized_by="manual", confidence=None, reviewed=True, transfer_id=None, invoice_id=None, series_id=None,
                    installment_n=None, installment_total=None, import_id=None, notes=None, due_date=None, paid_at=None,
                    category_id=None)
        base.update(v)
        base.setdefault("merchant", merchant_key(base["description"]))
        base.setdefault("dedupe_key", _gen_key())
        base["amount"] = D(base["amount"])
        self.counts["lancamentos_criados"] += 1
        return self.insert(TX, **base)

    # ------------------------------------------------------------------ carga
    def load(self) -> None:
        b = self.bind
        self.accounts = {a.id: a for a in self.rows(sa.select(L.accounts))}
        self.cats = {c.id: c for c in self.rows(sa.select(L.categories))}
        self.txs = self.rows(sa.select(L.transactions.c.id, L.transactions.c.account_id, L.transactions.c.date,
                                       L.transactions.c.amount, L.transactions.c.description, L.transactions.c.merchant,
                                       L.transactions.c.category_id, L.transactions.c.installment_n,
                                       L.transactions.c.installment_total, L.transactions.c.categorized_by)
                             .order_by(L.transactions.c.date, L.transactions.c.id))
        self.planned = self.rows(sa.select(L.planned).where(L.planned.c.active.is_(True)).order_by(L.planned.c.id))
        self.changes: dict[int, dict[date, object]] = defaultdict(dict)
        for ch in self.rows(sa.select(L.planned_changes)):
            self.changes[ch.planned_id][ch.month] = ch
        self.debts = self.rows(sa.select(L.debts).where(L.debts.c.active.is_(True)).order_by(L.debts.c.id))
        self.actions = self.rows(sa.select(L.actions).where(L.actions.c.active.is_(True)).order_by(L.actions.c.id))
        self.lines: dict[int, list] = defaultdict(list)
        for ln in self.rows(sa.select(L.action_lines).order_by(L.action_lines.c.position, L.action_lines.c.id)):
            self.lines[ln.action_id].append(ln)
        self.transfer_cats = {c.id for c in self.cats.values() if c.type == "transferencia"}
        self.tx_count = defaultdict(int)
        for t in self.txs:
            self.tx_count[t.account_id] += 1
        self.compensate: dict[int, Decimal] = defaultdict(lambda: ZERO)
        del b

    def balances(self, paid_only: bool) -> dict[int, Decimal]:
        q = sa.select(TX.c.account_id, sa.func.sum(TX.c.amount)).group_by(TX.c.account_id)
        if paid_only:
            q = q.where(TX.c.paid_at.is_not(None))
        moved = {aid: D(v) for aid, v in self.rows(q)}
        out = {}
        for a in self.rows(sa.select(ACC)):
            out[a.id] = D(a.opening_balance) + moved.get(a.id, ZERO)
        return out

    # ------------------------------------------------------------------ categorias
    def categories(self) -> None:
        groups: dict[tuple[str, str], list] = defaultdict(list)
        for c in self.cats.values():
            if c.type in ("despesa", "receita"):
                groups[(c.type, c.group)].append(c)
        for (type_, group), members in sorted(groups.items()):
            if type_ == "receita" and _norm(group) == "RECEITAS":
                continue  # receitas ficam todas como categorias principais
            if len(members) == 1 and members[0].name == group:
                continue
            parent = next((c for c in members if c.name == group), None)
            parent_id = parent.id if parent else self.insert(
                CAT, name=group, group=group, type=type_, sort_order=min(c.sort_order for c in members) - 1, active=True)
            self.counts["categorias_pai"] += 0 if parent else 1
            ids = [c.id for c in members if c.id != parent_id]
            if ids:
                self.bind.execute(sa.update(CAT).where(CAT.c.id.in_(ids)).values(parent_id=parent_id))

    def drop_transfer_categories(self) -> None:
        if not self.transfer_cats:
            return
        ids = list(self.transfer_cats)
        self.bind.execute(sa.update(RULE).where(RULE.c.category_id.in_(ids)).values(category_id=None, transfer=True))
        self.bind.execute(sa.delete(BUDGET).where(BUDGET.c.category_id.in_(ids)))
        self.bind.execute(sa.update(TX).where(TX.c.category_id.in_(ids)).values(category_id=None))
        self.bind.execute(sa.delete(CAT).where(CAT.c.id.in_(ids)))

    # ------------------------------------------------------------------ lançamentos existentes
    def transactions(self) -> None:
        b = self.bind
        b.execute(sa.update(TX).values(paid_at=TX.c.date))
        kinds = defaultdict(list)
        for t in self.txs:
            acc = self.accounts[t.account_id]
            if t.category_id in self.transfer_cats:
                k = "transferencia"
            elif t.category_id in self.cats:
                k = self.cats[t.category_id].type
            elif acc.kind == "cartao":
                k = "despesa"  # sem categoria no cartão: compra (negativo) ou estorno (positivo)
            else:
                k = "receita" if t.amount > 0 else "despesa"
            kinds[k].append(t.id)
        for k, ids in kinds.items():
            for i in range(0, len(ids), 500):
                b.execute(sa.update(TX).where(TX.c.id.in_(ids[i:i + 500])).values(kind=k))
        self.kind_of = {tid: k for k, ids in kinds.items() for tid in ids}

        # transferências: liga os dois lados (mesmo valor com sinal oposto, outra conta, até 3 dias de diferença)
        transfers = [t for t in self.txs if self.kind_of[t.id] == "transferencia"]
        by_amount: dict[Decimal, list] = defaultdict(list)
        for t in transfers:
            by_amount[D(t.amount)].append(t)
        paired: set[int] = set()
        for t in transfers:
            if t.id in paired:
                continue
            cands = [u for u in by_amount[-D(t.amount)] if u.id not in paired and u.id != t.id
                     and u.account_id != t.account_id and abs((u.date - t.date).days) <= 3]
            if not cands:
                continue
            u = min(cands, key=lambda x: (abs((x.date - t.date).days), x.id))
            tid = str(uuid.uuid4())
            b.execute(sa.update(TX).where(TX.c.id.in_([t.id, u.id])).values(transfer_id=tid))
            paired |= {t.id, u.id}
            self.counts["transferencias_ligadas"] += 1

    # ------------------------------------------------------------------ cartões
    def cards(self) -> None:
        self.invoices: dict[tuple[int, date], tuple[int, date]] = {}
        for a in list(self.accounts.values()):
            if a.kind == "cartao" and (not a.closing_day or not a.due_day):
                self.bind.execute(sa.update(ACC).where(ACC.c.id == a.id)
                                  .values(closing_day=a.closing_day or 1, due_day=a.due_day or 10))
                self.notes.append(f"Cartão {a.name}: sem dia de fechamento/vencimento; usado {a.closing_day or 1}/{a.due_day or 10} "
                                  "(como a versão anterior). Confira em Contas → Cartões.")
        self.accounts = {a.id: a for a in self.rows(sa.select(L.accounts))}
        card_txs = [t for t in self.txs if self.accounts[t.account_id].kind == "cartao"]
        payments = []
        for t in card_txs:
            if self.kind_of[t.id] == "transferencia" and t.amount > 0:
                payments.append(t)
                continue
            inv = self.invoice_for(t.account_id, t.date)
            self.bind.execute(sa.update(TX).where(TX.c.id == t.id).values(invoice_id=inv))
        for t in payments:  # pagamento: a fatura fechada mais recente antes da data (nenhuma = fatura anterior ao histórico)
            closed = [(closing, iid) for (aid, _m), (iid, closing) in self.invoices.items() if aid == t.account_id and closing < t.date]
            if closed:
                self.bind.execute(sa.update(TX).where(TX.c.id == t.id).values(invoice_id=max(closed)[1]))

        # parcelas do extrato ("PARC 03/10"): uma série por compra e as parcelas que ainda vão cair
        groups: dict[tuple, list] = defaultdict(list)
        for t in card_txs:
            if t.installment_total and t.installment_n and self.kind_of[t.id] != "transferencia":
                groups[(t.account_id, t.merchant, t.installment_total, abs(D(t.amount)))].append(t)
        for (aid, _merchant, total, value), items in groups.items():
            last = max(items, key=lambda x: (x.installment_n, x.date))
            n = last.installment_n
            day = last.date.day
            cat = last.category_id if last.category_id not in self.transfer_cats else None
            sid = self.insert(SER, kind="parcelado", tx_kind="despesa", account_id=aid, category_id=cat,
                              description=last.description, amount=value, frequency="mensal", day=day,
                              start_date=dt.shift_months(last.date, -(n - 1), day), end_date=None, count=total,
                              generated_until=dt.shift_months(last.date, total - n, day), notes=None)
            self.bind.execute(sa.update(TX).where(TX.c.id.in_([x.id for x in items])).values(series_id=sid))
            for k in range(1, total - n + 1):
                d = dt.shift_months(last.date, k, day)
                self.add_tx(kind="despesa", account_id=aid, date=d, paid_at=d, amount=D(last.amount),
                            description=_relabel(last.description, n, n + k, total), merchant=last.merchant,
                            category_id=cat, categorized_by=last.categorized_by, invoice_id=self.invoice_for(aid, d),
                            series_id=sid, installment_n=n + k, installment_total=total)
                self.counts["parcelas_futuras_cartao"] += 1

    def invoice_for(self, account_id: int, d: date) -> int:
        a = self.accounts[account_id]
        closing, due = a.closing_day or 1, a.due_day or 10
        m = dt.month_start(d)
        if d > dt.day_in_month(m, closing):
            m = dt.add_months(m, 1)
        key = (account_id, m)
        if key not in self.invoices:
            closing_date = dt.day_in_month(m, closing)
            due_date = dt.day_in_month(m if due > closing else dt.add_months(m, 1), due)
            iid = self.insert(INV, account_id=account_id, month=m, closing_date=closing_date, due_date=due_date)
            self.invoices[key] = (iid, closing_date)
            self.counts["faturas"] += 1
        return self.invoices[key][0]

    # ------------------------------------------------------------------ conta para o que não tinha conta
    def default_account(self, owner_id: int | None) -> int:
        liquid = [a for a in self.accounts.values() if a.kind in LIQUID and a.active]
        mine = ([a for a in liquid if a.owner_id == owner_id] if owner_id is not None else []) or liquid
        if mine:  # a conta corrente mais usada (do titular, se houver)
            return max(mine, key=lambda a: (a.kind == "corrente", self.tx_count[a.id], -a.id)).id
        aid = self.insert(ACC, name="Conta principal", kind="corrente", owner_id=None, opening_balance=ZERO, active=True)
        self.accounts = {a.id: a for a in self.rows(sa.select(L.accounts))}
        self.notes.append("Criada a conta “Conta principal” para receber previstos e parcelas que não tinham conta.")
        return aid

    # ------------------------------------------------------------------ previstos
    def planned_items(self) -> None:
        self.bases: dict[tuple[str, date], Decimal] = defaultdict(lambda: ZERO)  # valor de cada previsto por mês (Cockpit)
        self.pending: dict[tuple[str, date], list[tuple[int, str]]] = defaultdict(list)  # lançamentos pendentes criados
        self.pending_before: dict[date, Decimal] = defaultdict(lambda: ZERO)
        linked: set[int] = set()
        for p in self.planned:
            acc = self.default_account(p.owner_id)
            cat = p.category_id if p.category_id in self.cats and p.category_id not in self.transfer_cats else None
            sign = -1 if p.kind == "despesa" else 1
            mensal = p.recurrence == "mensal"
            day = p.due_day or 31
            until = (min(p.end_month, dt.add_months(self.current, 12)) if p.end_month else dt.add_months(self.current, 12)) \
                if mensal else p.start_month
            sid = None
            if mensal:
                floor = _floor(p)
                sid = self.insert(SER, kind="recorrente", tx_kind=p.kind, account_id=acc, category_id=cat, description=p.name,
                                  amount=D(p.amount), frequency="mensal", day=p.due_day or 31,
                                  start_date=dt.day_in_month(floor, day),
                                  end_date=dt.day_in_month(p.end_month, day) if p.end_month else None, count=None,
                                  generated_until=dt.day_in_month(until, day), notes=p.notes)
                self.counts["recorrencias"] += 1
            for o in self.occurrences(p, until):
                key = (_norm(p.name), o["month"])
                if o["status"] != "pulado":
                    self.bases[key] += o["amount"]
                if o["status"] == "pulado":
                    continue
                if o["status"] == "pago" and o["match"] is not None:
                    if sid and o["match"] not in linked:
                        self.bind.execute(sa.update(TX).where(TX.c.id == o["match"], TX.c.series_id.is_(None)).values(series_id=sid))
                        linked.add(o["match"])
                    continue
                value = D(o["amount"]) * sign
                if o["status"] == "pago":
                    paid_on = o["paid_on"] or o["due"]
                    self.add_tx(kind=p.kind, account_id=acc, date=o["due"], paid_at=paid_on, amount=value, description=p.name,
                                category_id=cat, series_id=sid, notes=p.notes)
                    self.compensate[acc] -= value  # o saldo atual da conta não muda
                    self.counts["previstos_pagos_a_mao"] += 1
                else:
                    tid = self.add_tx(kind=p.kind, account_id=acc, date=o["due"], amount=value, description=p.name,
                                      category_id=cat, series_id=sid, notes=p.notes)
                    self.pending[key].append((tid, p.kind))
                    self.pending_before[dt.month_start(o["due"])] += value
                    self.counts["previstos_pendentes"] += 1

    def occurrences(self, p, until: date) -> list[dict]:
        """As ocorrências do previsto, como a versão anterior calculava (planned.occurrences, congelado)."""
        changes = self.changes.get(p.id, {})
        floor = _floor(p)
        if p.recurrence == "pontual":
            originals = {p.start_month}
        else:
            last = min(p.end_month, until) if p.end_month else until
            originals = {dt.add_months(floor, k) for k in range(dt.months_between(floor, last) + 1)} if last >= floor else set()
        originals |= set(changes)
        out = []
        for orig in sorted(originals):
            if orig < floor or (p.recurrence == "mensal" and p.end_month and orig > p.end_month):
                continue
            if p.recurrence == "pontual" and orig != p.start_month:
                continue
            if _before_signup(p, orig):
                continue
            ch = changes.get(orig)
            month = ch.moved_to if ch is not None and ch.moved_to else orig
            amount = D(ch.amount if ch is not None and ch.amount is not None else p.amount)
            due = dt.day_in_month(month, p.due_day or 31)
            match = None
            if ch is not None and ch.skipped:
                status = "pulado"
            elif ch is not None and ch.paid is not None:
                status = "pago" if ch.paid else "pendente"
            else:
                match = self.statement_match(p, month) if month <= self.current else None
                status = "pago" if match is not None else "pendente"
            out.append({"month": month, "amount": amount, "due": due, "status": status, "match": match,
                        "paid_on": ch.paid_on if ch is not None and ch.paid else None})
        return out

    def statement_match(self, p, month: date) -> int | None:
        """Lançamento do extrato com o "texto no extrato" no mês e o sinal do previsto (reconhecimento automático)."""
        if not p.match_pattern:
            return None
        pat = p.match_pattern.strip().lower()
        end = dt.add_months(month, 1)
        for t in self.txs:
            if month <= t.date < end and (t.amount < 0 if p.kind == "despesa" else t.amount > 0) \
                    and (pat in t.description.lower() or pat in t.merchant.lower()):
                return t.id
        return None

    # ------------------------------------------------------------------ dívidas
    def loans(self) -> None:
        self.loan_of: dict[int, dict] = {}
        names = {(c.type, c.name): c.id for c in self.cats.values()}
        for d in self.debts:
            acc = self.default_account(d.owner_id)
            cat = names.get(("despesa", {"consignado": "Consignado", "financiamento": "Financiamento"}.get(d.kind, "Parcela de empréstimo")))
            installment = D(d.installment)
            rate = float(d.monthly_rate) if d.monthly_rate is not None else None
            if d.first_due and d.total_installments:
                dues = [dt.day_in_month(dt.add_months(dt.month_start(d.first_due), k), d.first_due.day)
                        for k in range(d.total_installments)]
                start, count, day = d.first_due, d.total_installments, d.first_due.day
            else:  # sem prazo (acordo, rotativo): parcelas estimadas pelo saldo informado, a partir do mês seguinte
                n = _open_term(installment, rate, D(d.balance))
                first = dt.add_months(self.current, 1)
                dues = [dt.add_months(first, k) for k in range(n)]
                start, count, day = first, n, 1
            sid = self.insert(SER, kind="emprestimo", tx_kind="despesa", account_id=acc, category_id=cat, description=d.name,
                              amount=installment, frequency="mensal", day=day, start_date=start, end_date=None, count=count,
                              generated_until=dues[-1] if dues else start, notes=None)
            self.insert(LOAN, series_id=sid, loan_kind=d.kind, creditor=d.creditor, monthly_rate=rate,
                        informed_balance=D(d.balance) if d.balance is not None else None, notes=d.notes)
            pending = []
            for i, due in enumerate(dues):
                if due > self.today:
                    tid = self.add_tx(kind="despesa", account_id=acc, date=due, amount=-installment, description=d.name,
                                      category_id=cat, series_id=sid, installment_n=i + 1, installment_total=count)
                    pending.append((tid, due))
                    self.pending_before[dt.month_start(due)] -= installment
            self.loan_of[d.id] = {"series": sid, "account": acc, "category": cat, "name": d.name, "rate": rate,
                                  "installment": installment, "pending": pending, "term": bool(d.first_due and d.total_installments),
                                  "balance": d.balance}
            self.counts["emprestimos"] += 1

    # ------------------------------------------------------------------ Cockpit: ações ligadas
    def cockpit(self) -> None:
        for a in self.actions:
            if a.kind == "quitacao":
                info = self.loan_of.get(a.debt_id)
                if not info or not a.month:
                    continue
                on = max(a.month, self.today)
                covered = [(tid, due) for tid, due in info["pending"] if due >= on]
                if not covered:
                    continue
                if info["term"]:
                    value = sum((info["installment"] / Decimal(str((1 + info["rate"]) ** ((due - on).days / 30))) if info["rate"]
                                 else info["installment"]) for _, due in covered)
                elif info["balance"] is not None:
                    value = D(info["balance"])
                else:
                    value = _present_value(info["installment"], info["rate"], len(covered))
                self.bind.execute(sa.delete(TX).where(TX.c.id.in_([tid for tid, _ in covered])))
                self.add_tx(kind="despesa", account_id=info["account"], date=on, amount=-D(value),
                            description=f"Quitação {info['name']}", category_id=info["category"], series_id=info["series"],
                            notes="Quitação programada no Cockpit (versão anterior)")
                self.bind.execute(sa.update(SER).where(SER.c.id == info["series"]).values(end_date=on))
                self.counts["acoes_aplicadas"] += 1
                continue
            applied = False
            for ln in self.lines.get(a.id, []):
                if ln.factor is not None:
                    base = self.bases.get((_norm(ln.base), ln.base_month or ln.month)) if ln.base else None
                    value = D(Decimal(str(ln.factor)) * base) if base is not None else None
                else:
                    value = D(ln.amount) if ln.amount is not None else None
                if value is None:
                    self.notes.append(f"Cockpit “{a.name}” / “{ln.label}”: sem valor de referência; linha não aplicada.")
                    continue
                if ln.op == "substituir":
                    created = self.pending.get((_norm(ln.target), ln.month), [])
                    if not created:
                        self.notes.append(f"Cockpit “{a.name}” / “{ln.label}”: “{ln.target}” não está pendente em "
                                          f"{ln.month:%m/%Y}; linha não aplicada.")
                        continue
                    (first, kind), rest = created[0], created[1:]
                    if value <= 0:
                        self.bind.execute(sa.delete(TX).where(TX.c.id.in_([first] + [x for x, _ in rest])))
                    else:
                        self.bind.execute(sa.update(TX).where(TX.c.id == first)
                                          .values(amount=-abs(value) if kind == "despesa" else abs(value)))
                        if rest:
                            self.bind.execute(sa.delete(TX).where(TX.c.id.in_([x for x, _ in rest])))
                    applied = True
                elif value:
                    kind = "receita" if ln.direction == "entrada" else "despesa"
                    self.add_tx(kind=kind, account_id=self.default_account(None), date=dt.month_end(ln.month),
                                amount=abs(value) if kind == "receita" else -abs(value), description=ln.label,
                                notes=f"Cockpit: {a.name}")
                    applied = True
            self.counts["acoes_aplicadas"] += int(applied)

    # ------------------------------------------------------------------ fim
    def apply_compensation(self) -> None:
        for aid, delta in self.compensate.items():
            if delta:
                cur = D(self.bind.execute(sa.select(ACC.c.opening_balance).where(ACC.c.id == aid)).scalar())
                self.bind.execute(sa.update(ACC).where(ACC.c.id == aid).values(opening_balance=cur + delta))


def _floor(p) -> date:
    """Primeiro mês que conta (regra da versão anterior): série mensal começa no mês do cadastro se o início é anterior."""
    if p.recurrence == "pontual":
        return p.start_month
    created = dt.month_start(_as_date(p.created_at)) if p.created_at else p.start_month
    return max(p.start_month, created)


def _before_signup(p, orig: date) -> bool:
    if p.recurrence != "mensal" or not p.created_at:
        return False
    created = _as_date(p.created_at)
    return p.start_month < dt.month_start(created) == orig and dt.day_in_month(orig, p.due_day or 31) < created


def _as_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return datetime.fromisoformat(str(v)).date()


def _open_term(installment: Decimal, rate: float | None, balance: Decimal) -> int:
    import math
    inst, bal = float(installment), float(balance)
    if inst <= 0 or bal <= 0:
        return 0
    if not rate:
        return math.ceil(bal / inst - 1e-9)
    if inst <= bal * rate:
        return 0
    return math.ceil(-math.log(1 - rate * bal / inst) / math.log(1 + rate) - 1e-9)


def _present_value(installment: Decimal, rate: float | None, n: int) -> Decimal:
    if n <= 0:
        return ZERO
    if rate:
        return D(float(installment) * (1 - (1 + rate) ** -n) / rate)
    return D(installment * n)


def _relabel(desc: str, old: int, new: int, total: int) -> str:
    """'LOJA PARC 03/10' → 'LOJA PARC 05/10' (a descrição das parcelas futuras mostra o número certo)."""
    import re
    pat = re.compile(rf"\b0?{old}\s*(/|de)\s*0?{total}\b", re.IGNORECASE)
    width = 2 if re.search(rf"\b0{old}\s*(/|de)", desc, re.IGNORECASE) or old >= 10 else 1
    return pat.sub(lambda m: f"{new:0{width}d}{'/' if m.group(1) == '/' else ' de '}{total:0{width}d}", desc, count=1)


def convert(bind, today: date | None = None) -> dict:
    today = today or dt.today()
    c = Converter(bind, today)
    c.load()
    before = c.balances(paid_only=False)
    n_before = len(c.txs)
    c.categories()
    c.transactions()
    c.cards()
    c.planned_items()
    c.loans()
    c.cockpit()
    c.apply_compensation()
    c.drop_transfer_categories()

    after = c.balances(paid_only=True)
    accounts = {a.id: a for a in c.rows(sa.select(ACC))}
    check, wrong = [], []
    for aid, a in sorted(accounts.items()):
        if a.kind == "cartao":
            continue
        b, n = before.get(aid, ZERO), after.get(aid, ZERO)
        check.append({"conta": a.name, "antes": str(b), "depois": str(n)})
        if b != n:
            wrong.append(f"{a.name}: {b} → {n}")
    if wrong:
        raise RuntimeError("Migração interrompida: o saldo mudou em " + "; ".join(wrong))

    pending_after: dict[date, Decimal] = defaultdict(lambda: ZERO)
    liquid_ids = [aid for aid, a in accounts.items() if a.kind != "cartao"]
    if liquid_ids:
        for d, v in c.rows(sa.select(TX.c.date, TX.c.amount).where(TX.c.paid_at.is_(None), TX.c.account_id.in_(liquid_ids))):
            pending_after[dt.month_start(d)] += D(v)
    months = [dt.add_months(c.current, k) for k in range(-1, 12)]
    return {
        "executada_em": today.isoformat(),
        "lancamentos_antes": n_before,
        "lancamentos_depois": c.bind.execute(sa.select(sa.func.count()).select_from(TX)).scalar(),
        "saldos": check,
        "pendente_por_mes": [{"mes": m.isoformat()[:7], "antes": str(c.pending_before.get(m, ZERO)),
                              "depois": str(pending_after.get(m, ZERO))} for m in months
                             if c.pending_before.get(m) or pending_after.get(m)],
        **dict(c.counts),
        "observacoes": c.notes + (["A diferença no pendente por mês vem das ações ligadas do Cockpit, agora lançadas."]
                                  if c.counts.get("acoes_aplicadas") else []),
    }
