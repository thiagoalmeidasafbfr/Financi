"""Planejamento: orçamento por categoria, sugestão, metas e compromissos."""
from tests.conftest import account, cat, ok, tx


def test_budget_month_view(client):
    a = account(client)
    food, market, rest = cat(client, "Alimentação"), cat(client, "Supermercado"), cat(client, "Restaurantes")
    ok(client.put("/api/budgets", json={"category_id": food, "amount": 1000}))
    ok(client.put("/api/budgets", json={"category_id": cat(client, "Lazer"), "amount": 300, "month": "2026-11-01"}))
    tx(client, account_id=a, amount=700, description="Mercado", category_id=market, date="2026-11-03")
    tx(client, account_id=a, amount=450, description="Jantar", category_id=rest, date="2026-11-08")
    tx(client, account_id=a, kind="receita", amount=5000, description="Salário", category_id=cat(client, "Salário"), date="2026-11-05")
    v = ok(client.get("/api/budgets", params={"month": "2026-11-01"}))
    row = next(r for r in v["rows"] if r["name"] == "Alimentação")
    assert row["limit"] == 1000 and row["spent"] == 1150 and row["remaining"] == -150 and row["pct"] == 1.15
    assert {c["name"]: c["spent"] for c in row["children"]}["Supermercado"] == 700
    assert v["totals"]["limit"] == 1300 and v["totals"]["over"] == ["Alimentação"] and v["income"] == 5000
    assert v["totals"]["free"] == 3700
    # dezembro: só o padrão (o de lazer era só de novembro)
    dec = ok(client.get("/api/budgets", params={"month": "2026-12-01"}))
    assert dec["totals"]["limit"] == 1000
    ok(client.put("/api/budgets", json={"category_id": food, "amount": 0}))  # zero remove
    assert ok(client.get("/api/budgets", params={"month": "2026-12-01"}))["totals"]["limit"] == 0
    r = client.put("/api/budgets", json={"category_id": cat(client, "Salário"), "amount": 10})
    assert r.status_code == 400


def test_budget_remainder_enters_projection(client):
    a = account(client, opening_balance=2000)
    ok(client.put("/api/budgets", json={"category_id": cat(client, "Alimentação"), "amount": 800}))
    tx(client, account_id=a, amount=300, description="Mercado", category_id=cat(client, "Supermercado"), date="2026-11-03")
    p = ok(client.get("/api/reports/projection", params={"months": 2}))["months"]
    assert p[0]["orcamento"] == 500 and p[0]["fim"] == 1200  # 2000 − 300 já gastos − 500 que ainda faltam gastar
    assert p[1]["orcamento"] == 800 and p[1]["fim"] == 400
    assert ok(client.get("/api/dashboard"))["previsto_fim_mes"] == 1200


def test_suggest(client):
    a = account(client)
    for m in ("08", "09", "10"):
        tx(client, account_id=a, amount=600, description="Mercado", category_id=cat(client, "Supermercado"), date=f"2026-{m}-10")
    s = ok(client.get("/api/budgets/suggest", params={"month": "2026-11-01"}))
    assert s == [{"category_id": cat(client, "Alimentação"), "name": "Alimentação", "amount": 600.0}]


def test_goals(client):
    a = account(client, "Poupança viagem", "poupanca", opening_balance=1500)
    g1 = ok(client.post("/api/goals", json={"name": "Viagem", "target": 6000, "target_date": "2027-11-15", "account_id": a}), 201)["id"]
    g2 = ok(client.post("/api/goals", json={"name": "Reserva", "target": 10000}), 201)["id"]
    ok(client.post(f"/api/goals/{g2}/contributions", json={"amount": 2500, "date": "2026-11-01"}), 201)
    ok(client.post(f"/api/goals/{g2}/contributions", json={"amount": -500}), 201)
    gs = {g["id"]: g for g in ok(client.get("/api/goals"))}
    assert gs[g1]["progress"] == 1500 and gs[g1]["pct"] == 0.25 and gs[g1]["months_left"] == 12
    assert gs[g1]["monthly_needed"] == 375
    assert gs[g2]["progress"] == 2000 and len(gs[g2]["contributions"]) == 2 and gs[g2]["monthly_needed"] is None
    r = client.post(f"/api/goals/{g1}/contributions", json={"amount": 10})
    assert r.status_code == 400  # meta ligada a conta acompanha o saldo
    assert client.post("/api/goals", json={"name": "", "target": 10}).status_code == 400


def test_commitments_and_reliefs(client):
    a = account(client)
    tx(client, account_id=a, kind="receita", amount=10000, description="Salário", date="2026-11-05", repeat={"frequency": "mensal"})
    tx(client, account_id=a, amount=2000, description="Aluguel", date="2026-11-10", repeat={"frequency": "mensal"})
    tx(client, account_id=a, amount=1500, description="Carro", date="2026-11-20", installments=3, paid=False)
    tx(client, account_id=a, amount=300, description="IPVA", date="2027-01-15", paid=False)
    tx(client, account_id=a, amount=99, description="Café", date="2026-11-02")  # gasto do dia a dia: não é compromisso
    c = ok(client.get("/api/commitments", params={"months": 4}))
    m = c["months"]
    assert [r["fixas"] for r in m] == [2000] * 4 and [r["parcelas"] for r in m] == [500, 500, 500, 0]
    assert m[2]["avulsas"] == 300 and m[0]["comprometido"] == 2500 and m[0]["pct"] == 0.25 and m[0]["livre"] == 7500
    assert c["reliefs"][0]["label"] == "Carro" and c["reliefs"][0]["from_month"] == "2027-02-01"
    assert {d["label"] for d in c["detail"]["fixas"]} == {"Aluguel"}


def test_goal_history_and_pace(client):
    """A tela da meta: quanto havia no fim de cada mês, o ritmo dos últimos 3 meses e quando chega nesse ritmo."""
    g = ok(client.post("/api/goals", json={"name": "Reserva", "target": 3000}), 201)["id"]
    for day, amount in [("2026-07-20", 400), ("2026-08-20", 300), ("2026-09-20", 300), ("2026-10-20", 300), ("2026-11-10", 300)]:
        ok(client.post(f"/api/goals/{g}/contributions", json={"amount": amount, "date": day}), 201)
    h = ok(client.get(f"/api/goals/{g}/history"))
    assert [(p["month"], p["value"]) for p in h["points"]] == [
        ("2026-07-01", 400), ("2026-08-01", 700), ("2026-09-01", 1000), ("2026-10-01", 1300), ("2026-11-01", 1600)]
    # em 15/08 havia 400; hoje 1600: 1200 em 3 meses = 400/mês; faltam 1400 → 4 meses (março)
    assert h["pace"] == 400 and h["eta_months"] == 4 and h["eta"] == "2027-03-01"

    a = account(client, "Poupança", "poupanca", opening_balance=1000)
    tx(client, account_id=a, kind="receita", amount=500, description="Guardei", date="2026-10-05")
    linked = ok(client.post("/api/goals", json={"name": "Carro", "target": 1200, "account_id": a}), 201)["id"]
    h = ok(client.get(f"/api/goals/{linked}/history"))
    assert h["points"][-1]["value"] == 1500 and h["eta"] is None  # já atingida
    assert client.get("/api/goals/999/history").status_code == 404
