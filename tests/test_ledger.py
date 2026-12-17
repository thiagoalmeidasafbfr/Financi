"""Lançamentos: criar, pagar, editar, excluir, transferências e saldos."""
from datetime import date

from tests.conftest import TODAY, account, balance, cat, items, ok, tx


def test_expense_income_and_balance(client):
    a = account(client, opening_balance=1000)
    tx(client, account_id=a, amount=250.5, description="Mercado", category_id=cat(client, "Supermercado"), date="2026-11-10")
    tx(client, account_id=a, kind="receita", amount=3000, description="Salário", category_id=cat(client, "Salário"),
       date="2026-11-05")
    tx(client, account_id=a, amount=400, description="Luz", date="2026-11-25")  # futuro: pendente
    assert balance(client, a) == 1000 - 250.5 + 3000
    month = items(client, start="2026-11-01", end="2026-11-30")
    assert month["count"] == 3
    assert month["totals"] == {"receitas": 3000.0, "despesas": 650.5, "resultado": 2349.5, "pendente": -400.0}
    st = {i["description"]: i["status"] for i in month["items"]}
    assert st == {"Mercado": "pago", "Salário": "pago", "Luz": "pendente"}


def test_pay_pending_debits_account(client):
    """Regressão: marcar como pago tem que sair da conta (antes não saía de lugar nenhum)."""
    a = account(client, opening_balance=1000)
    t = tx(client, account_id=a, amount=300, description="Escola", date="2026-11-10", paid=False)["items"][0]
    assert t["status"] == "atrasado" and balance(client, a) == 1000
    paid = ok(client.post(f"/api/transactions/{t['id']}/pay", json={"amount": 310}))
    assert paid["status"] == "pago" and paid["paid_at"] == TODAY.isoformat() and paid["amount"] == -310
    assert balance(client, a) == 690
    ok(client.put(f"/api/transactions/{t['id']}", json={"paid": False}))
    assert balance(client, a) == 1000


def test_validations(client):
    a = account(client)
    r = tx(client, 400, account_id=a, amount=10, date="2026-12-01", paid=True)
    assert "futura" in r["detail"]
    assert "receita" in tx(client, 400, account_id=a, kind="receita", category_id=cat(client, "Supermercado"))["detail"]
    assert client.post("/api/transactions", json={"kind": "despesa", "account_id": a, "amount": 0}).json()["detail"] == "Confira valor"
    assert tx(client, 400, account_id=a, installments=3, repeat={"frequency": "mensal"})["detail"].startswith("Escolha repetir")
    archived = account(client, "Velha")
    ok(client.put(f"/api/accounts/{archived}", json={"active": False}))
    assert "arquivada" in tx(client, 400, account_id=archived)["detail"]


def test_transfer_between_accounts(client):
    a, b = account(client, "Corrente", opening_balance=500), account(client, "Poupança", "poupanca")
    r = tx(client, kind="transferencia", account_id=a, to_account_id=b, amount=200, date="2026-11-14")
    assert r["created"] == 2
    t = r["items"][0]
    assert t["other_account"] in ("Corrente", "Poupança")
    assert balance(client, a) == 300 and balance(client, b) == 200
    month = items(client, start="2026-11-01", end="2026-11-30")
    assert month["totals"]["receitas"] == 0 and month["totals"]["despesas"] == 0  # transferência não é receita nem despesa
    out = next(i for i in month["items"] if i["amount"] < 0)
    ok(client.put(f"/api/transactions/{out['id']}", json={"amount": 250}))
    assert balance(client, a) == 250 and balance(client, b) == 250
    ok(client.delete(f"/api/transactions/{out['id']}"))
    assert balance(client, a) == 500 and balance(client, b) == 0
    assert "diferentes" in tx(client, 400, kind="transferencia", account_id=a, to_account_id=a)["detail"]


def test_edit_changes_kind_and_category(client):
    a = account(client)
    t = tx(client, account_id=a, amount=80, description="Reembolso médico", date="2026-11-02")["items"][0]
    r = ok(client.put(f"/api/transactions/{t['id']}", json={"kind": "receita", "category_id": cat(client, "Reembolsos")}))
    assert r["kind"] == "receita" and r["amount"] == 80 and r["category"] == "Reembolsos"
    # vira transferência (ex.: PIX para a própria poupança), achando o outro lado
    b = account(client, "Poupança", "poupanca")
    t2 = tx(client, account_id=a, amount=500, description="PIX", date="2026-11-03")["items"][0]
    r = ok(client.put(f"/api/transactions/{t2['id']}", json={"kind": "transferencia", "to_account_id": b}))
    assert r["kind"] == "transferencia" and r["other_account"] == "Poupança" and r["category_id"] is None
    assert balance(client, b) == 500
    # e volta a ser despesa: o outro lado criado automaticamente some
    r = ok(client.put(f"/api/transactions/{t2['id']}", json={"kind": "despesa"}))
    assert r["kind"] == "despesa" and r["transfer_id"] is None and balance(client, b) == 0


def test_filters(client):
    a, b = account(client, "A"), account(client, "B")
    food = cat(client, "Alimentação")
    tx(client, account_id=a, amount=10, description="Padaria", category_id=cat(client, "Padaria e café"), date="2026-11-01")
    tx(client, account_id=b, amount=20, description="Uber", category_id=cat(client, "Apps de transporte"), date="2026-11-02")
    tx(client, account_id=b, amount=30, description="Conta futura", date="2026-11-30", paid=False)
    assert items(client, category_id=food)["count"] == 1  # a principal inclui as subcategorias
    assert items(client, account_id=b)["count"] == 2
    assert items(client, status="pendente")["count"] == 1 and items(client, status="atrasado")["count"] == 0
    assert items(client, q="pada")["items"][0]["description"] == "Padaria"
    assert items(client, category_id=0)["count"] == 1  # sem categoria
    assert items(client, start=date(2026, 11, 2), end=date(2026, 11, 2))["count"] == 1


def test_guess_and_quick(client):
    a = account(client)
    tx(client, account_id=a, amount=12, description="Café da esquina", category_id=cat(client, "Padaria e café"),
       date="2026-11-01")
    assert client.get("/api/transactions/guess", params={"description": "café da ESQUINA"}).json()["category_id"] == cat(
        client, "Padaria e café")
    assert client.get("/api/transactions/guess", params={"description": "UBER *TRIP"}).json()["category_id"] == cat(
        client, "Apps de transporte")  # pelas regras padrão
    q = client.get("/api/transactions/quick").json()
    assert q["account_id"] == a and cat(client, "Padaria e café") in q["frequent"]["despesa"]


def test_bulk_category_and_export(client):
    a = account(client)
    ids = [tx(client, account_id=a, amount=v, description=f"Item {v}", date="2026-11-01")["items"][0]["id"] for v in (1, 2)]
    assert ok(client.post("/api/transactions/bulk-category", json={"ids": ids, "category_id": cat(client, "Pets")}))["updated"] == 2
    assert items(client, category_id=cat(client, "Pets"))["count"] == 2
    csv = client.get("/api/transactions/export.csv").text
    assert csv.startswith("\ufeffData;") and "Item 1" in csv and "-1,00" in csv
