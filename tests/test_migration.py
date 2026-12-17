"""Migração do banco da versão anterior para o livro-caixa único: os saldos não podem mudar."""
import json
import os
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import MetaData, create_engine, inspect, select, text

from app import migrations
from app.db import Base
from app.migrations import legacy as L
from tests.conftest import TMP


@pytest.fixture()
def old_db():
    # com TEST_DATABASE_URL (PostgreSQL), o ensaio roda no mesmo tipo de banco da produção
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{TMP}/legacy-{datetime.now().timestamp()}.db"
    engine = create_engine(url)
    if engine.dialect.name != "sqlite":
        from app.db import engine as app_engine
        app_engine.dispose()
        md = MetaData()
        md.reflect(engine)
        md.drop_all(engine)
    L.metadata.create_all(engine)
    with engine.begin() as c:
        ins = lambda table, **kw: c.execute(table.insert().values(**kw)).inserted_primary_key[0]  # noqa: E731
        ana = ins(L.people, name="Ana")
        cats = {}
        for name, group, kind in [("Supermercado", "Alimentação", "despesa"), ("Restaurantes", "Alimentação", "despesa"),
                                  ("Aluguel", "Moradia", "despesa"), ("Escola", "Educação", "despesa"),
                                  ("Consignado", "Dívidas", "despesa"), ("Impostos", "Impostos", "despesa"),
                                  ("Salário", "Receitas", "receita"), ("Fatura de cartão", "Transferências", "transferencia")]:
            cats[name] = ins(L.categories, name=name, group=group, type=kind, sort_order=len(cats))
        checking = ins(L.accounts, name="Corrente", kind="corrente", owner_id=ana, opening_balance=Decimal("100"), active=True)
        cc = ins(L.accounts, name="Cartão", kind="cartao", closing_day=25, due_day=5, credit_limit=Decimal("5000"),
                 opening_balance=0, active=True)
        wallet = ins(L.accounts, name="Carteira", kind="dinheiro", opening_balance=Decimal("50"), active=True)

        def t(acc, d, amount, desc, merchant, cat=None, n=None, total=None):
            return ins(L.transactions, account_id=acc, date=d, amount=Decimal(str(amount)), description=desc, merchant=merchant,
                       category_id=cats.get(cat), reviewed=False, installment_n=n, installment_total=total,
                       dedupe_key=f"k{acc}-{d}-{amount}-{desc}")
        t(checking, date(2026, 10, 5), 8000, "CREDITO SALARIO", "SALARIO", "Salário")
        t(checking, date(2026, 10, 10), -2000, "PIX ALUGUEL", "ALUGUEL", "Aluguel")
        t(checking, date(2026, 10, 12), -1500, "PAGTO FATURA", "PAGTO FATURA", "Fatura de cartão")
        t(cc, date(2026, 9, 20), -1500, "SUPERMERCADO X", "SUPERMERCADO X", "Supermercado")
        t(cc, date(2026, 10, 12), 1500, "PAGAMENTO RECEBIDO", "PAGAMENTO RECEBIDO", "Fatura de cartão")
        t(cc, date(2026, 10, 1), -100, "LOJA X PARC 02/05", "LOJA X", "Restaurantes", 2, 5)
        t(wallet, date(2026, 11, 1), -20, "FEIRA", "FEIRA", "Supermercado")

        signup = datetime(2026, 8, 1, 9, 0)
        rent = ins(L.planned, name="Aluguel", kind="despesa", category_id=cats["Aluguel"], amount=Decimal("2000"),
                   recurrence="mensal", start_month=date(2026, 8, 1), due_day=10, match_pattern="ALUGUEL", active=True,
                   created_at=signup)
        ins(L.planned_changes, planned_id=rent, month=date(2026, 9, 1), paid=True, paid_on=date(2026, 9, 10), skipped=False)
        ins(L.planned_changes, planned_id=rent, month=date(2026, 11, 1), skipped=True)
        ins(L.planned, name="Escola", kind="despesa", category_id=cats["Escola"], amount=Decimal("1200"), recurrence="mensal",
            start_month=date(2026, 9, 1), end_month=date(2027, 6, 1), due_day=15, active=True, created_at=signup)
        ins(L.planned, name="IPVA", kind="despesa", category_id=cats["Impostos"], amount=Decimal("1500"), recurrence="pontual",
            start_month=date(2027, 1, 1), due_day=20, active=True, created_at=signup)
        cons = ins(L.debts, name="Consignado PAN", kind="consignado", creditor="PAN", owner_id=ana, installment=Decimal("450"),
                   monthly_rate=Decimal("0.0189"), first_due=date(2025, 6, 5), total_installments=48, active=True)
        ins(L.debts, name="Acordo Loja", kind="acordo", installment=Decimal("500"), monthly_rate=Decimal("0.02"),
            balance=Decimal("3000"), active=True)
        ins(L.budgets, category_id=cats["Supermercado"], amount=Decimal("1500"))
        ins(L.rules, pattern="PAGTO FATURA", match="contains", category_id=cats["Fatura de cartão"], source="padrao")
        ins(L.rules, pattern="SALARIO", match="contains", category_id=cats["Salário"], source="padrao")
        ins(L.actions, name="Quitação PAN", kind="quitacao", active=True, debt_id=cons, month=date(2027, 3, 10))
        g = ins(L.groupings, name="Folha")
        ins(L.grouping_members, grouping_id=g, ref="plan:Salário")
        c.execute(L.meta.insert().values(key="schema", value="abc"))
    yield engine
    engine.dispose()


def balances(conn):
    rows = conn.execute(text("""SELECT a.name, a.opening_balance + COALESCE(SUM(t.amount), 0) FROM fin_accounts a
        LEFT JOIN fin_transactions t ON t.account_id = a.id AND t.paid_at IS NOT NULL GROUP BY a.id, a.name, a.opening_balance""")).all()
    return {n: Decimal(str(v)).quantize(Decimal("0.01")) for n, v in rows}


def test_legacy_database_is_converted(old_db):
    assert migrations.upgrade(old_db) is True
    assert migrations.upgrade(old_db) is False  # já em dia: não faz nada
    insp = inspect(old_db)
    tables = set(insp.get_table_names())
    assert {"fin_series", "fin_invoices", "fin_loans", "fin_goals"} <= tables
    assert {"fin_legacy_planned", "fin_legacy_debts", "fin_legacy_actions", "fin_legacy_groupings"} <= tables
    assert "fin_planned" not in tables
    assert {c["name"] for c in insp.get_columns("fin_categories")} >= {"kind", "parent_id"}
    md = MetaData()
    md.reflect(old_db)
    with old_db.connect() as c:
        # saldos das contas preservados (o pagamento "à mão" da versão anterior não tirava da conta: foi compensado)
        b = balances(c)
        assert b["Corrente"] == Decimal("4600.00") and b["Carteira"] == Decimal("30.00")
        tx = md.tables["fin_transactions"]
        rows = c.execute(select(tx)).mappings().all()
        by_desc = {}
        for r in rows:
            by_desc.setdefault(r["description"], []).append(r)
        # transferência: os dois lados do pagamento da fatura ficam ligados, e o do cartão na fatura de setembro
        pay = by_desc["PAGTO FATURA"][0]
        card_side = by_desc["PAGAMENTO RECEBIDO"][0]
        assert pay["kind"] == card_side["kind"] == "transferencia" and pay["transfer_id"] == card_side["transfer_id"]
        inv = md.tables["fin_invoices"]
        sept = c.execute(select(inv).where(inv.c.id == card_side["invoice_id"])).mappings().one()
        assert sept["month"] == date(2026, 9, 1)
        # parcelas futuras da compra parcelada no cartão
        loja = [r for r in rows if r["description"].startswith("LOJA X")]
        assert sorted(r["installment_n"] for r in loja) == [2, 3, 4, 5] and len({r["series_id"] for r in loja}) == 1
        # previstos viraram recorrências: setembro pago (à mão), outubro reconhecido no extrato, novembro pulado
        rent = sorted((r for r in rows if r["series_id"] and r["description"] in ("Aluguel", "PIX ALUGUEL")), key=lambda r: r["date"])
        assert [(r["date"].month, r["paid_at"] is not None) for r in rent[:3]] == [(8, False), (9, True), (10, True)]
        assert all(r["date"] != date(2026, 11, 10) for r in rent)
        escola = sorted((r for r in rows if r["description"] == "Escola"), key=lambda r: r["date"])
        assert escola[0]["date"] == date(2026, 9, 15) and escola[-1]["date"] == date(2027, 6, 15)
        assert all(r["paid_at"] is None for r in escola)
        ipva = by_desc["IPVA"][0]
        assert ipva["date"] == date(2027, 1, 20) and ipva["paid_at"] is None and ipva["series_id"] is None
        # empréstimos: a quitação ligada no Cockpit virou lançamento e as parcelas depois dela saíram
        loans = c.execute(text("SELECT l.loan_kind, s.description, s.count FROM fin_loans l JOIN fin_series s ON s.id = l.series_id")).all()
        assert {r[1] for r in loans} == {"Consignado PAN", "Acordo Loja"}
        quit = by_desc["Quitação Consignado PAN"][0]
        assert quit["date"] == date(2027, 3, 10) and quit["paid_at"] is None and quit["amount"] < 0
        pan = [r for r in rows if r["description"] == "Consignado PAN"]
        assert pan and max(r["date"] for r in pan) < date(2027, 3, 10)
        # categorias: grupos viram categorias principais; a de transferência sai
        cats = c.execute(text("SELECT c.name, p.name FROM fin_categories c LEFT JOIN fin_categories p ON p.id = c.parent_id")).all()
        parents = dict(cats)
        assert parents["Supermercado"] == "Alimentação" and parents["Salário"] is None and "Fatura de cartão" not in parents
        rules = dict(c.execute(text("SELECT pattern, transfer FROM fin_rules")).all())
        assert rules == {"PAGTO FATURA": True, "SALARIO": False}  # regra da categoria de transferência vira "transferência"
        report = json.loads(c.execute(text("SELECT value FROM fin_meta WHERE key = 'migracao_v2'")).scalar())
        assert {s["conta"] for s in report["saldos"]} >= {"Corrente", "Carteira"}
        assert all(s["antes"] == s["depois"] for s in report["saldos"])
        assert c.execute(text("SELECT COUNT(*) FROM fin_meta WHERE key = 'schema'")).scalar() == 0


def test_new_database_gets_defaults(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/novo.db")
    assert migrations.upgrade(engine) is True
    with engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM fin_categories WHERE parent_id IS NULL")).scalar() > 10
        assert c.execute(text("SELECT COUNT(*) FROM fin_rules")).scalar() > 100
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())
    engine.dispose()
