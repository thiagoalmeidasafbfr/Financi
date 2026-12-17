"""Relatórios e Início: os mesmos números em todas as telas."""
from tests.conftest import account, card, cat, items, ok, tx


def scenario(client):
    a = account(client, "Corrente", opening_balance=1000)
    b = account(client, "Poupança", "poupanca", opening_balance=500)
    account(client, "Corretora", "investimento", opening_balance=9000)
    c = card(client)
    tx(client, account_id=a, kind="receita", amount=6000, description="Salário", category_id=cat(client, "Salário"), date="2026-11-05")
    tx(client, account_id=a, amount=1800, description="Aluguel", category_id=cat(client, "Aluguel"), date="2026-11-10")
    tx(client, account_id=c, amount=600, description="Mercado", category_id=cat(client, "Supermercado"), date="2026-11-12")
    tx(client, account_id=c, amount=1200, description="TV", category_id=cat(client, "Eletrônicos"), date="2026-11-13", installments=4)
    tx(client, account_id=a, amount=250, description="Luz", category_id=cat(client, "Energia"), date="2026-11-25", paid=False)
    tx(client, account_id=a, kind="receita", amount=400, description="Freela", category_id=cat(client, "Freelance e extras"),
       date="2026-11-28", paid=False)
    tx(client, account_id=a, amount=300, description="Mercado out", category_id=cat(client, "Supermercado"), date="2026-10-20")
    tx(client, kind="transferencia", account_id=a, to_account_id=b, amount=1000, date="2026-11-14")
    return a, b, c


def test_same_numbers_everywhere(client):
    scenario(client)
    month = items(client, start="2026-11-01", end="2026-11-30")["totals"]
    summary = ok(client.get("/api/reports/summary", params={"start": "2026-11-01", "end": "2026-11-30"}))["rows"][0]
    dash = ok(client.get("/api/dashboard"))["mes"]
    budget = ok(client.get("/api/budgets", params={"month": "2026-11-01"}))
    cats = ok(client.get("/api/reports/categories", params={"start": "2026-11-01", "end": "2026-11-30"}))
    expected_exp = 1800 + 600 + 300 + 250  # parcela 1/4 da TV conta em novembro
    assert month["despesas"] == summary["despesas"] == dash["despesas"] == budget["totals"]["spent"] == cats["total"] == expected_exp
    assert month["receitas"] == summary["receitas"] == dash["receitas"] == budget["income"] == 6400
    assert dash["receitas_pagas"] == 6000 and dash["despesas_pagas"] == 2700
    assert {r["name"]: r["total"] for r in cats["rows"]}["Alimentação"] == 600 and cats["previous_total"] == 300


def test_dashboard_balances_and_projection(client):
    scenario(client)
    d = ok(client.get("/api/dashboard"))
    assert d["saldo"] == 1000 + 6000 - 1800 - 300 + 500 == 5400 and d["investimentos"] == 9000
    # disponível: saldo − contas a pagar no mês − faturas que vencem até o fim do mês (a de novembro fechou dia 5: vazia)
    assert d["a_pagar"] == 250 and d["faturas"] == 0 and d["disponivel"] == 5150
    assert d["previsto_fim_mes"] == 5400 + 400 - 250
    assert [p["description"] for p in d["proximos"]] == ["Luz"]
    assert d["comparacao"]["anterior"]["despesas"] == 300 and d["historico"][-1]["receitas"] == 6400
    assert {c["name"] for c in d["contas"]} == {"Corrente", "Poupança", "Corretora"}
    proj = ok(client.get("/api/reports/projection", params={"months": 3}))["months"]
    assert proj[1]["faturas"] == 900  # dezembro: mercado + 1ª parcela da TV
    assert proj[2]["faturas"] == 300 and proj[2]["inicio"] == proj[1]["fim"]


def test_balance_history_and_person_filter(client):
    ana = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    a = account(client, "Da Ana", owner_id=ana, opening_balance=100)
    j = account(client, "Conjunta", opening_balance=1000)
    tx(client, account_id=a, kind="receita", amount=50, description="Pix", date="2026-10-03")
    tx(client, account_id=j, amount=200, description="Feira", date="2026-11-03")
    hist = ok(client.get("/api/reports/balance", params={"months": 3}))
    assert [(h["month"], h["balance"]) for h in hist] == [("2026-09-01", 1100), ("2026-10-01", 1150), ("2026-11-01", 950)]
    assert ok(client.get("/api/dashboard", params={"person": ana}))["saldo"] == 150
    assert ok(client.get("/api/dashboard", params={"person": "conjunto"}))["saldo"] == 800
    assert items(client, person=ana)["count"] == 1
    assert client.get("/api/dashboard", params={"person": "xyz"}).status_code == 400


def test_summary_by_year(client):
    a = account(client)
    tx(client, account_id=a, amount=100, description="A", date="2025-12-10")
    tx(client, account_id=a, amount=200, description="B", date="2026-02-10")
    r = ok(client.get("/api/reports/summary", params={"start": "2025-01-01", "end": "2026-12-31", "by": "year"}))
    assert [(x["period"], x["despesas"]) for x in r["rows"]] == [("2025-01-01", 100), ("2026-01-01", 200)]
