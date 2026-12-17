"""Aviso de orçamento a 75% (Início) e a base do plano das metas (quanto sobra por mês)."""
from tests.conftest import account, cat, ok, tx


def test_budget_alert_from_75_percent(client):
    a = account(client, opening_balance=5000)
    food, fun = cat(client, "Alimentação"), cat(client, "Lazer")
    ok(client.put("/api/budgets", json={"category_id": food, "amount": 400}))
    ok(client.put("/api/budgets", json={"category_id": fun, "amount": 200}))
    tx(client, account_id=a, amount=250, description="Mercado", date="2026-11-05", category_id=cat(client, "Supermercado"))
    tx(client, account_id=a, amount=100, description="Cinema", date="2026-11-06", category_id=fun)
    assert ok(client.get("/api/dashboard"))["alertas_orcamento"] == []  # 62% e 50%: nada ainda

    tx(client, account_id=a, amount=60, description="Padaria", date="2026-11-10", category_id=cat(client, "Padaria e café"))
    al = ok(client.get("/api/dashboard"))["alertas_orcamento"]
    assert [x["name"] for x in al] == ["Alimentação"]
    assert al[0]["spent"] == 310 and al[0]["left"] == 90 and not al[0]["over"]
    assert al[0]["days_left"] == 16  # de 15 a 30 de novembro

    tx(client, account_id=a, amount=120, description="Show", date="2026-11-12", category_id=fun)
    al = ok(client.get("/api/dashboard"))["alertas_orcamento"]
    assert [x["name"] for x in al] == ["Lazer", "Alimentação"]  # estourado primeiro
    assert al[0]["over"] and al[0]["left"] == -20


def test_goal_capacity(client):
    assert ok(client.get("/api/goals/capacity")) == {"media_sobra": None, "meses": 0}
    a = account(client)
    for m, (inc, out) in {"2026-08": (5000, 4000), "2026-09": (5000, 4500), "2026-10": (5000, 3500)}.items():
        tx(client, account_id=a, kind="receita", amount=inc, description="Salário", date=f"{m}-05")
        tx(client, account_id=a, amount=out, description="Gastos", date=f"{m}-10")
    tx(client, account_id=a, amount=9000, description="Mês corrente não entra", date="2026-11-10")
    assert ok(client.get("/api/goals/capacity")) == {"media_sobra": 1000, "meses": 3}
