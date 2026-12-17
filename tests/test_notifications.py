"""Sino de avisos e perfil: avisos calculados dos dados, que respeitam as preferências; primeiros passos."""
from datetime import date

from app.core import dates
from app.services import series
from tests.conftest import account, card, cat, ok, tx


def bell(client, **params):
    return ok(client.get("/api/notifications", params=params))


def titles(items):
    return [n["title"] for n in items]


def test_profile_and_first_steps(client):
    p = ok(client.get("/api/profile"))
    assert p["name"] is None and not p["ocultar_primeiros_passos"] and all(p["avisos"].values())
    assert p["passos"] == {"conta": False, "lancamento": False, "orcamento": False, "meta": False}

    a = account(client)
    tx(client, account_id=a, amount=50, description="Café", date="2026-11-10")
    ok(client.post("/api/goals", json={"name": "Viagem", "target": 3000}), 201)
    assert ok(client.get("/api/profile"))["passos"] == {"conta": True, "lancamento": True, "orcamento": False, "meta": True}

    p = ok(client.put("/api/profile", json={"name": "  Ana ", "avisos": {"fim_de_semana": False}, "ocultar_primeiros_passos": True}))
    assert p["name"] == "Ana" and p["ocultar_primeiros_passos"]
    assert not p["avisos"]["fim_de_semana"] and p["avisos"]["orcamento"]
    p = ok(client.put("/api/profile", json={"avisos": {"orcamento": False}}))  # só muda o que veio
    assert p["name"] == "Ana" and not p["avisos"]["fim_de_semana"] and not p["avisos"]["orcamento"]
    assert client.put("/api/profile", json={"avisos": {"inventado": True}}).status_code == 400
    assert client.put("/api/profile", json={"name": "x" * 41}).status_code == 422

    ok(client.post("/api/reset", json={"confirmation": "APAGAR"}))  # apagar tudo leva o perfil junto
    assert ok(client.get("/api/profile"))["name"] is None


def test_bell_from_the_data(client):
    a = account(client, opening_balance=5000)
    tx(client, account_id=a, amount=300, description="Escola", date="2026-11-10", paid=False)
    tx(client, account_id=a, amount=180, description="Luz", date="2026-11-16", paid=False)
    tx(client, account_id=a, kind="receita", amount=900, description="Freela", date="2026-11-15", paid=False)
    late_card = card(client, "Cartão", closing_day=5, due_day=12)
    tx(client, account_id=late_card, amount=250, description="Loja", date="2026-10-20")
    soon_card = card(client, "Visa", closing_day=9, due_day=16)
    tx(client, account_id=soon_card, amount=100, description="Farmácia", date="2026-11-01")
    ok(client.put("/api/budgets", json={"category_id": cat(client, "Alimentação"), "amount": 400}))
    tx(client, account_id=a, amount=320, description="Mercado", date="2026-11-05", category_id=cat(client, "Supermercado"))
    g = ok(client.post("/api/goals", json={"name": "Reserva", "target": 1000}), 201)["id"]
    ok(client.post(f"/api/goals/{g}/contributions", json={"amount": 1000, "date": "2026-11-01"}), 201)

    items = bell(client)
    by = {n["title"]: n for n in items}
    assert titles(items) == ["1 lançamento atrasado", "Fatura do Cartão vencida", "Fatura do Visa vence amanhã",
                             "Freela entra hoje", "Luz vence amanhã", "Alimentação: 80% do limite", "Meta atingida: Reserva"]
    assert by["1 lançamento atrasado"]["text"].startswith("O mais antigo é Escola, de 10/11.")
    assert by["Fatura do Cartão vencida"]["text"] == "R$ 250,00 a pagar desde 12/11." and by["Fatura do Cartão vencida"]["tone"] == "neg"
    assert by["Luz vence amanhã"]["text"] == "R$ 180,00 a pagar."
    assert by["Alimentação: 80% do limite"]["text"] == "Restam R$ 80,00 para 16 dias."
    assert by["Alimentação: 80% do limite"]["href"] == "#/planejamento/orcamento"
    assert len({n["id"] for n in items}) == len(items)

    # o id muda quando a situação muda: o aviso volta como novo
    before = by["Alimentação: 80% do limite"]["id"]
    tx(client, account_id=a, amount=100, description="Feira", date="2026-11-14", category_id=cat(client, "Alimentação"))
    over = next(n for n in bell(client) if n["kind"] == "orcamento")
    assert over["title"] == "Alimentação passou do limite" and over["id"] != before

    ok(client.put("/api/profile", json={"avisos": {"orcamento": False, "metas": False}}))
    assert not {"orcamento", "metas"} & {n["kind"] for n in bell(client)}


def test_month_turn_weekend_and_savings(client):
    dates.freeze(date(2026, 11, 2))  # segunda-feira, começo do mês
    series.reset_refresh()
    a = account(client)
    tx(client, account_id=a, kind="receita", amount=5000, description="Salário", date="2026-09-05")
    tx(client, account_id=a, amount=4000, description="Gastos", date="2026-09-15")
    tx(client, account_id=a, kind="receita", amount=5000, description="Salário", date="2026-10-05")
    tx(client, account_id=a, amount=2000, description="Gastos", date="2026-10-15")
    for d in ("2026-10-04", "2026-10-11", "2026-10-18", "2026-10-25"):  # domingos normais
        tx(client, account_id=a, amount=100, description="Passeio", date=d)
    tx(client, account_id=a, amount=300, description="Festa", date="2026-10-31")  # sábado
    tx(client, account_id=a, amount=100, description="Almoço", date="2026-11-01")  # domingo

    by = {n["kind"]: n for n in bell(client)}
    assert by["poupanca"]["title"] == "Sobrou mais em outubro"
    assert by["poupanca"]["text"].startswith("R$ 2.300,00, R$ 1.300,00 a mais que em setembro.")
    assert by["fim_de_semana"]["text"] == "R$ 400,00 no sábado e domingo, R$ 300,00 acima da média das 4 semanas anteriores."
    assert by["fechamento"]["title"] == "Como foi outubro?"
    assert by["fechamento"]["href"] == "#/relatorios?view=geral&per=mes&ref=2026-10-01"

    for day, title in ((28, "O mês fecha em 2 dias"), (29, "O mês fecha amanhã"), (30, "O mês fecha hoje")):
        dates.freeze(date(2026, 11, day))
        assert {n["kind"]: n for n in bell(client)}["fechamento"]["title"] == title
