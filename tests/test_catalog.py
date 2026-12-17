"""Cadastros: pessoas, contas, cartões e categorias (com subcategorias)."""
from app.db import engine
from tests.conftest import account, balance, card, cat, items, ok, tx


def test_people_and_owner_filter(client):
    ana = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    assert client.post("/api/people", json={"name": "ana"}).status_code == 409
    a = account(client, "Da Ana", owner_id=ana)
    account(client, "Conjunta")
    assert [x["name"] for x in client.get("/api/accounts", params={"person": ana}).json()] == ["Da Ana"]
    ok(client.delete(f"/api/people/{ana}"), 204)
    assert next(x for x in client.get("/api/accounts").json() if x["id"] == a)["owner_id"] is None


def test_account_lifecycle(client):
    a = account(client, "Nubank", institution="Nu", opening_balance=250)
    tx(client, account_id=a, amount=50, date="2026-11-01")
    acc = next(x for x in client.get("/api/accounts").json() if x["id"] == a)
    assert acc["balance"] == 200 and acc["transactions"] == 1 and acc["institution"] == "Nu"
    assert client.put(f"/api/accounts/{a}", json={"kind": "cartao", "closing_day": 1, "due_day": 8}).status_code == 400
    ok(client.put(f"/api/accounts/{a}", json={"active": False}))
    assert a not in [x["id"] for x in client.get("/api/accounts").json()]
    assert a in [x["id"] for x in client.get("/api/accounts", params={"archived": True}).json()]
    ok(client.put(f"/api/accounts/{a}", json={"active": True, "opening_balance": 300}))
    assert balance(client, a) == 250
    assert ok(client.delete(f"/api/accounts/{a}"))["removed"] == 1


def test_delete_account_keeps_other_side_of_transfer(client):
    a, b = account(client, "A", opening_balance=100), account(client, "B")
    tx(client, kind="transferencia", account_id=a, to_account_id=b, amount=40, date="2026-11-01")
    ok(client.delete(f"/api/accounts/{a}"))
    left = items(client)["items"]
    assert len(left) == 1 and left[0]["transfer_id"] is None and balance(client, b) == 40


def test_card_payment_account(client):
    a = account(client)
    c = card(client, payment_account_id=a)
    acc = next(x for x in client.get("/api/accounts").json() if x["id"] == c)
    assert acc["payment_account_id"] == a and acc["limit_available"] == 5000
    assert client.put(f"/api/accounts/{c}", json={"payment_account_id": c}).status_code == 400


def test_categories_tree_and_delete_with_move(client):
    tree = client.get("/api/categories").json()
    food = next(c for c in tree if c["name"] == "Alimentação")
    assert food["kind"] == "despesa" and {k["name"] for k in food["children"]} >= {"Supermercado", "Delivery"}
    sub = ok(client.post("/api/categories", json={"name": "Feira", "parent_id": food["id"]}), 201)
    assert sub["kind"] == "despesa" and sub["parent_id"] == food["id"]
    assert client.post("/api/categories", json={"name": "feira", "parent_id": food["id"]}).status_code == 409
    assert client.post("/api/categories", json={"name": "Neto", "parent_id": sub["id"]}).status_code == 400
    assert client.post("/api/categories", json={"name": "Bônus", "kind": "receita", "parent_id": food["id"]}).status_code == 400
    a = account(client)
    tx(client, account_id=a, amount=30, description="Feira", category_id=sub["id"], date="2026-11-02")
    ok(client.put("/api/budgets", json={"category_id": sub["id"], "amount": 200}))
    target = cat(client, "Supermercado")
    ok(client.delete(f"/api/categories/{sub['id']}", params={"move_to": target}), 204)
    assert items(client, category_id=target)["count"] == 1
    assert ok(client.get("/api/budgets"))["totals"]["limit"] == 200
    assert client.delete(f"/api/categories/{target}", params={"move_to": cat(client, "Salário")}).status_code == 400


def test_validation_message_in_portuguese(client):
    r = client.post("/api/transactions", json={"kind": "despesa"})
    assert r.status_code == 422 and r.json()["detail"] == "Confira conta, valor"
    assert client.get("/api/transactions/999").json()["detail"] == "Lançamento não encontrado"
    assert client.get("/api/status").json()["database"] == engine.dialect.name
