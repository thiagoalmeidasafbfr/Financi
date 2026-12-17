"""Visão geral e insights em linguagem simples (Relatórios): números e frases vêm dos lançamentos."""
from tests.conftest import account, cat, ok, tx


def insights(client, **params):
    return ok(client.get("/api/reports/insights", params=params))


def by_kind(r):
    return {i["kind"]: i for i in r["insights"]}


def test_month_overview_and_plain_language(client):
    a = account(client, opening_balance=1000)
    food, market, fun = cat(client, "Alimentação"), cat(client, "Supermercado"), cat(client, "Lazer")
    tx(client, account_id=a, kind="receita", amount=5000, description="Salário", date="2026-10-05")
    tx(client, account_id=a, amount=400, description="Mercado", date="2026-10-08", category_id=market)
    tx(client, account_id=a, amount=300, description="Show", date="2026-10-10", category_id=fun)
    tx(client, account_id=a, amount=900, description="Depois do dia 15 não compara", date="2026-10-25", category_id=fun)
    tx(client, account_id=a, kind="receita", amount=5000, description="Salário", date="2026-11-05")
    tx(client, account_id=a, amount=700, description="Mercado grande", date="2026-11-07", category_id=market)
    tx(client, account_id=a, amount=100, description="Cinema", date="2026-11-14", category_id=fun)  # sábado
    tx(client, account_id=a, amount=200, description="Feira agendada", date="2026-11-25", category_id=market)  # depois de hoje

    r = insights(client)  # mês corrente (hoje é 15/11)
    assert r["label"] == "novembro de 2026" and r["current"]
    assert r["receitas"] == 5000 and r["despesas"] == 1000 and r["resultado"] == 4000
    assert round(r["poupanca"], 2) == 0.8
    assert r["dias"] == 15 and round(r["media_dia"], 2) == round(800 / 15, 2)  # média só até hoje
    # mês em andamento: até hoje contra outubro até o dia 15 (o gasto de 25/10 e o agendado de 25/11 ficam de fora)
    assert r["previous"]["end"] == "2026-10-15" and r["previous"]["partial"] and r["previous"]["despesas"] == 700
    assert r["to_date"] == {"end": "2026-11-15", "receitas": 5000, "despesas": 800}
    assert [(c["name"], c["total"], c["to_date"], c["previous"]) for c in r["categories"]] == [
        ("Alimentação", 900, 700, 400), ("Lazer", 100, 100, 300)]
    assert r["categories"][0]["category_id"] == food
    home = ok(client.get("/api/dashboard"))["categorias"]  # o Início usa a mesma comparação justa
    assert [(c["name"], c["total"], c["to_date"], c["previous"]) for c in home] == [
        ("Alimentação", 900, 700, 400), ("Lazer", 100, 100, 300)]
    assert len(r["trend"]) == 6 and r["trend"][-1]["despesas"] == 1000 and r["trend"][-2]["despesas"] == 1600
    assert len(r["daily"]) == 30 and r["daily"][6]["despesas"] == 700
    assert [t["description"] for t in r["largest"]] == ["Mercado grande", "Feira agendada", "Cinema"]

    k = by_kind(r)
    assert k["subiu"]["title"] == "Alimentação subiu 75% em novembro"
    assert k["subiu"]["text"] == ("R$ 700,00 até hoje, R$ 300,00 a mais que até a mesma data de outubro. "
                                  "A maior parte veio de Supermercado. É a maior categoria: 90% dos gastos.")
    assert "maior" not in k  # já dito no "subiu"
    assert k["caiu"]["title"] == "Lazer caiu 67% em novembro" and k["caiu"]["tone"] == "pos"
    assert k["poupanca"]["title"] == "Sobrou 80% do que entrou"
    assert k["maior_gasto"]["text"] == "R$ 700,00 em 07/11, em Alimentação."

    past = insights(client, date="2026-10-01")  # mês fechado compara com o mês inteiro anterior
    assert not past["current"] and not past["previous"]["partial"] and past["despesas"] == 1600
    assert by_kind(past)["maior"]["title"] == "Lazer foi a maior categoria em outubro"
    assert by_kind(past)["maior"]["text"] == "R$ 1.200,00, 75% de tudo o que você gastou."


def test_week_and_year_and_empty(client):
    assert by_kind(insights(client))["vazio"]["title"] == "Ainda sem movimento neste período"
    a = account(client)
    fun = cat(client, "Lazer")
    tx(client, account_id=a, kind="receita", amount=3000, description="Salário", date="2026-11-09")
    tx(client, account_id=a, amount=200, description="Bar", date="2026-11-14", category_id=fun)  # sábado
    tx(client, account_id=a, amount=150, description="Almoço", date="2026-11-15", category_id=fun)  # domingo
    tx(client, account_id=a, amount=50, description="Café", date="2026-11-10", category_id=fun)

    w = insights(client, period="semana")
    assert (w["start"], w["end"], w["label"]) == ("2026-11-09", "2026-11-15", "9 a 15 de novembro")
    assert len(w["daily"]) == 7 and len(w["trend"]) == 8
    k = by_kind(w)
    assert "poupanca" not in k  # na semana a taxa de poupança engana
    assert k["fim_de_semana"]["title"] == "88% dos gastos foram no fim de semana"
    assert k["maior"]["title"] == "Lazer foi a maior categoria nesta semana"

    y = insights(client, period="ano")
    assert y["label"] == "2026" and y["daily"] == [] and len(y["trend"]) == 5 and y["despesas"] == 400


def test_recurring_costs_and_person_filter(client):
    ana = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    mine = account(client, "Da Ana", owner_id=ana)
    theirs = account(client, "Conjunta")
    tx(client, account_id=mine, kind="receita", amount=4000, description="Salário", date="2026-11-05")
    tx(client, account_id=mine, amount=1300, description="Aluguel", date="2026-11-10", repeat={"frequency": "mensal"},
       category_id=cat(client, "Moradia"))
    tx(client, account_id=theirs, amount=40, description="Streaming", date="2026-11-12", repeat={"frequency": "mensal"})
    tx(client, account_id=mine, amount=500, description="Seguro anual", date="2026-03-01", repeat={"frequency": "anual"})

    r = insights(client)
    assert [(x["description"], x["per_month"]) for x in r["recurring"]] == [
        ("Aluguel", 1300), ("Seguro anual", 41.67), ("Streaming", 40)]
    assert r["recurring"][0]["next_date"] == "2026-12-10" and r["recurring_month"] == 1381.67
    assert by_kind(r)["recorrentes"]["title"] == "Contas fixas levam 35% da renda"

    only = insights(client, person=str(ana))
    assert [x["description"] for x in only["recurring"]] == ["Aluguel", "Seguro anual"]
    assert only["despesas"] == 1300


def test_bad_period_falls_back_to_month(client):
    assert insights(client, period="decada")["period"] == "mes"
