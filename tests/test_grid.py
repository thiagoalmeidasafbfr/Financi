"""Mês a mês (planilha do planejamento), excluir vários lançamentos e apagar a base inteira."""
from tests.conftest import account, balance, card, cat, items, ok, tx


def grid(client, **params):
    return ok(client.get("/api/planning/grid", params={"months": 6, **params}))


def row(g, label):
    return next(r for s in g["sections"] for r in s["rows"] if r["label"] == label)


def values(r):
    return [c["v"] if c else None for c in r["cells"]]


def section(g, key):
    return next(s for s in g["sections"] if s["key"] == key)


def test_rent_changed_in_one_month(client):
    """Aluguel de 1.300 todo mês; em fevereiro muda só aquele mês; de abril em diante passa a 1.400."""
    a = account(client, opening_balance=10000)
    tx(client, account_id=a, amount=1300, description="Aluguel", date="2026-11-10", repeat={"frequency": "mensal"},
       category_id=cat(client, "Aluguel"))
    g = grid(client)
    assert g["months"][0] == "2026-11-01" and len(g["months"]) == 6
    r = row(g, "Aluguel")
    assert r["type"] == "series" and r["editable"] and r["series_kind"] == "recorrente"
    assert values(r) == [1300] * 6 and all(len(c["ids"]) == 1 for c in r["cells"])
    assert section(g, "fixas")["rows"] == [r]

    feb = r["cells"][3]["ids"][0]  # fev/27
    ok(client.put(f"/api/transactions/{feb}", json={"amount": 1150}, params={"scope": "one"}))
    assert values(row(grid(client), "Aluguel")) == [1300, 1300, 1300, 1150, 1300, 1300]

    apr = row(grid(client), "Aluguel")["cells"][5]["ids"][0]
    ok(client.put(f"/api/transactions/{apr}", json={"amount": 1400}, params={"scope": "next"}))
    g = grid(client, months=12)
    assert values(row(g, "Aluguel")) == [1300, 1300, 1300, 1150, 1300, 1400, 1400, 1400, 1400, 1400, 1400, 1400]
    assert ok(client.get("/api/series"))[0]["amount"] == 1400  # o modelo também: os meses gerados depois vêm com 1.400

    # zerar um mês: excluir só aquela ocorrência (a série continua)
    dec = row(g, "Aluguel")["cells"][1]["ids"][0]
    ok(client.delete(f"/api/transactions/{dec}", params={"scope": "one"}))
    assert values(row(grid(client), "Aluguel"))[:3] == [1300, None, 1300]
    # excluir a linha a partir de um mês (encerrar)
    mar = row(grid(client), "Aluguel")["cells"][4]["ids"][0]
    ok(client.delete(f"/api/transactions/{mar}", params={"scope": "next"}))
    assert values(row(grid(client), "Aluguel")) == [1300, None, 1300, 1150, None, None]
    assert balance(client, a) == 10000 - 1300  # só novembro foi pago (era o mês da compra)


def test_sections_totals_and_projection(client):
    a = account(client, opening_balance=5000)
    c = card(client, closing_day=5, due_day=12)
    tx(client, account_id=a, kind="receita", amount=8000, description="Salário", date="2026-12-05",
       repeat={"frequency": "mensal"}, category_id=cat(client, "Salário"))
    tx(client, account_id=c, amount=1200, description="Geladeira", date="2026-11-20", installments=3)
    tx(client, account_id=a, amount=900, description="IPVA", date="2027-01-20", paid=False)
    tx(client, account_id=a, amount=80, description="Farmácia", date="2026-11-03", category_id=cat(client, "Farmácia"))
    tx(client, account_id=a, amount=50, description="Conta atrasada", date="2026-10-20", paid=False)
    g = grid(client)
    assert values(row(g, "Salário")) == [None, 8000, 8000, 8000, 8000, 8000]
    assert values(row(g, "Geladeira")) == [400, 400, 400, None, None, None]
    assert row(g, "Geladeira")["series_kind"] == "parcelado"
    ipva = row(g, "IPVA")
    assert ipva["type"] == "scheduled" and values(ipva) == [None, None, 900, None, None, None]
    saude = row(g, "Saúde")
    assert saude["type"] == "category" and not saude["editable"] and values(saude)[0] == 80
    late = row(g, "Conta atrasada")
    assert late["late"]["v"] == 50 and values(late) == [None] * 6
    assert g["totals"]["late_saidas"] == 50
    t = g["totals"]
    assert t["entradas"][1] == 8000 and t["saidas"][0] == 480 and t["saidas"][2] == 1300
    assert t["resultado"][1] == 8000 - 400
    proj = ok(client.get("/api/reports/projection", params={"months": 6}))
    assert t["saldo"] == [m["fim"] for m in proj["months"]]

    # a célula traz os lançamentos: a lista da tela vem pelo filtro ids
    ids = row(g, "Geladeira")["cells"][0]["ids"]
    got = items(client, ids=",".join(map(str, ids)))["items"]
    assert [x["description"] for x in got] == ["Geladeira"]


def test_person_filter(client):
    ana = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    a = account(client, "Conta Ana", owner_id=ana)
    b = account(client, "Conta conjunta")
    tx(client, account_id=a, amount=100, description="Academia", date="2026-11-20", repeat={"frequency": "mensal"})
    tx(client, account_id=b, amount=200, description="Luz", date="2026-11-20", repeat={"frequency": "mensal"})
    labels = lambda g: {r["label"] for s in g["sections"] for r in s["rows"]}  # noqa: E731
    assert labels(grid(client)) == {"Academia", "Luz"}
    assert labels(grid(client, person=str(ana))) == {"Academia"}
    assert labels(grid(client, person="conjunto")) == {"Luz"}


def test_bulk_delete(client):
    a = account(client, opening_balance=1000)
    b = account(client, "Poupança", kind="poupanca")
    one = tx(client, account_id=a, amount=10, description="Café", date="2026-11-10")["items"][0]["id"]
    two = tx(client, account_id=a, amount=20, description="Pão", date="2026-11-11")["items"][0]["id"]
    tr = tx(client, kind="transferencia", account_id=a, to_account_id=b, amount=300, date="2026-11-12")["items"][0]
    rec = tx(client, account_id=a, amount=50, description="Streaming", date="2026-11-05", repeat={"frequency": "mensal"})
    first = rec["items"][0]["id"]
    r = ok(client.post("/api/transactions/bulk-delete", json={"ids": [one, two, tr["id"], first, 999999]}))
    assert r["removed"] == 5  # transferência sai com os dois lados; o id que não existe é ignorado
    assert balance(client, a) == 1000 and balance(client, b) == 0
    left = items(client, q="Streaming")["items"]
    assert len(left) == 12 and first not in {t["id"] for t in left}  # a recorrência continua
    assert client.post("/api/transactions/bulk-delete", json={"ids": []}).status_code == 422


def test_reset_everything(client):
    assert ok(client.get("/api/migration-report")) is not None
    ana = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    a = account(client, owner_id=ana, opening_balance=100)
    c = card(client, payment_account_id=a)
    tx(client, account_id=a, amount=1300, description="Aluguel", date="2026-11-10", repeat={"frequency": "mensal"})
    tx(client, account_id=c, amount=600, description="Sofá", date="2026-11-10", installments=3)
    ok(client.put("/api/budgets", json={"category_id": cat(client, "Alimentação"), "amount": 800}))
    ok(client.post("/api/goals", json={"name": "Viagem", "target": 5000}), 201)
    custom = ok(client.post("/api/categories", json={"name": "Minha categoria", "kind": "despesa"}), 201)["id"]
    before = ok(client.get("/api/reset"))
    assert before["lancamentos"] > 10 and before["contas"] == 2 and before["pessoas"] == 1

    r = client.post("/api/reset", json={"confirmation": "apagar tudo"})
    assert r.status_code == 400 and "APAGAR" in r.json()["detail"]
    assert ok(client.get("/api/reset"))["contas"] == 2  # nada saiu

    assert ok(client.post("/api/reset", json={"confirmation": "apagar"}))["removed"]["contas"] == 2
    after = ok(client.get("/api/reset"))
    assert after["lancamentos"] == after["contas"] == after["pessoas"] == after["metas"] == after["orcamentos"] == 0
    assert after["regras"] > 0  # as regras de partida voltam
    cats = ok(client.get("/api/categories"))
    assert any(x["name"] == "Moradia" for x in cats) and custom not in {x["id"] for x in cats}
    assert ok(client.get("/api/accounts")) == [] and ok(client.get("/api/people")) == []
    assert ok(client.get("/api/migration-report")) is None  # o relatório da atualização não vale mais
    # o app segue funcionando do zero
    a = account(client, opening_balance=50)
    tx(client, account_id=a, amount=10, description="Café", date="2026-11-15")
    assert balance(client, a) == 40
