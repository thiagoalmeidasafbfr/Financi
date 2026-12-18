"""Empréstimos: parcelas, saldo devedor (valor presente), quitação antecipada e dívida sem prazo."""
from datetime import date
from decimal import Decimal

from app.services.loans import open_term_installments
from tests.conftest import account, balance, items, ok


def loan(client, a, **kw):
    body = {"name": "Consignado", "loan_kind": "consignado", "installment": 500, "monthly_rate": 2, "first_due": "2026-06-10",
            "total": 12, "account_id": a, **kw}
    return ok(client.post("/api/loans", json=body), 201)["id"]


def test_term_loan_status(client):
    a = account(client)
    lid = loan(client, a)
    v = ok(client.get("/api/loans"))
    x = v["loans"][0]
    # parcelas de jun a nov já venceram: dadas como pagas no cadastro; faltam dez..mai
    assert x["paid"] == 6 and x["remaining"] == 6 and x["next_due"] == "2026-12-10" and x["end_date"] == "2027-05-10"
    assert x["total_left"] == 3000 and x["balance"] == 2808.44 and x["interest_left"] == round(3000 - x["balance"], 2)
    assert v["monthly"] == 500 and v["balance"] == x["balance"] and v["avalanche"] == [lid]
    assert items(client, q="Consignado")["count"] == 6
    assert x["installment"] == 500 and x["monthly_rate"] == 2.0
    # o Início mostra o resumo dos contratos ativos
    assert ok(client.get("/api/dashboard"))["consignados"] == {"count": 1, "monthly": 500, "balance": x["balance"]}


def test_paid_count_and_overdue(client):
    a = account(client)
    loan(client, a, paid_count=4)  # duas vencidas (set, out... nov) ficam em atraso
    x = ok(client.get("/api/loans"))["loans"][0]
    assert x["paid"] == 4 and x["remaining"] == 8 and x["overdue"] == 2


def test_payoff_preview_and_register(client):
    a = account(client, opening_balance=10000)
    lid = loan(client, a)
    p = ok(client.get(f"/api/loans/{lid}/payoff", params={"on": "2026-11-20"}))
    assert p["installments"] == 6 and p["total_left"] == 3000 and p["savings"] == round(3000 - p["value"], 2) and p["savings"] > 0
    t = ok(client.post(f"/api/loans/{lid}/payoff", json={"date": "2026-11-15", "paid": True, "amount": 2750}))
    assert t["description"] == "Quitação Consignado" and t["amount"] == -2750 and t["status"] == "pago"
    assert balance(client, a) == 7250
    x = ok(client.get("/api/loans"))["loans"][0]
    assert not x["active"] and x["payoff"]["amount"] == 2750 and x["remaining"] == 0 and x["balance"] == 0
    assert "Não há parcelas" in client.get(f"/api/loans/{lid}/payoff", params={"on": "2026-12-01"}).json()["detail"]


def test_open_term_agreement(client):
    a = account(client)
    assert open_term_installments(Decimal(500), 0.02, Decimal(5000)) == 12
    assert open_term_installments(Decimal(50), 0.02, Decimal(5000)) == 0  # não cobre os juros
    ok(client.post("/api/loans", json={"name": "Acordo", "loan_kind": "acordo", "installment": 500, "monthly_rate": 2,
                                        "balance": 5000, "account_id": a}), 201)
    x = ok(client.get("/api/loans"))["loans"][0]
    assert x["remaining"] == 12 and x["next_due"] == "2026-12-15"
    r = client.post("/api/loans", json={"name": "Rotativo", "installment": 50, "monthly_rate": 2, "balance": 5000, "account_id": a})
    assert r.status_code == 400 and "juros" in r.json()["detail"]


def test_edit_and_delete_loan(client):
    a = account(client)
    lid = loan(client, a)
    ok(client.put(f"/api/loans/{lid}", json={"installment": 520, "monthly_rate": 1.5, "creditor": "Banco X"}))
    x = ok(client.get("/api/loans"))["loans"][0]
    assert x["installment"] == 520 and x["creditor"] == "Banco X" and x["total_left"] == 3120
    ok(client.delete(f"/api/loans/{lid}"))
    assert ok(client.get("/api/loans"))["loans"] == [] and items(client)["count"] == 0
    assert date(2026, 1, 1)


def test_effective_rate_from_amount_received(client):
    from app.services.loans import implied_rate
    assert abs(implied_rate(Decimal(1000), Decimal(100), 12, date(2026, 1, 10)) - 0.029229) < 0.00001  # Price clássica
    assert implied_rate(Decimal(1200), Decimal(100), 12, date(2026, 1, 10)) == 0.0  # sem juros
    assert implied_rate(None, Decimal(100), 12, date(2026, 1, 10)) is None
    a = account(client)
    lid = loan(client, a, monthly_rate=None, principal=15000, total=48, first_due="2026-12-05", installment=520,
               contracted_on="2026-11-05")
    x = next(x for x in ok(client.get("/api/loans"))["loans"] if x["id"] == lid)
    assert x["monthly_rate"] is None and x["rate_source"] == "valor recebido" and 2.2 < x["implied_rate"] < 2.35
    assert x["rate"] == x["implied_rate"] and abs(x["annual_rate"] - ((1 + x["rate"] / 100) ** 12 - 1) * 100) < 0.01
    assert x["principal"] == 15000 and x["total_cost"] == 520 * 48 and x["total_interest"] == 520 * 48 - 15000
    assert x["balance"] < x["total_left"]  # o saldo devedor já desconta os juros pelo custo efetivo
    # com a taxa do contrato, ela manda; o custo efetivo continua aparecendo
    ok(client.put(f"/api/loans/{lid}", json={"monthly_rate": 1.9}))
    x = next(x for x in ok(client.get("/api/loans"))["loans"] if x["id"] == lid)
    assert x["rate"] == 1.9 and x["rate_source"] == "contrato" and x["implied_rate"] > 2.2


def test_simulate_payoff_on_a_future_date(client):
    a = account(client, opening_balance=20000)
    tx_body = {"kind": "receita", "account_id": a, "amount": 5000, "description": "Salário", "date": "2026-11-05",
               "repeat": {"frequency": "mensal"}}
    ok(client.post("/api/transactions", json=tx_body), 201)
    lid = loan(client, a)  # 12 × 500 a 2% a.m., de jun/26 a mai/27; faltam dez..mai
    v = ok(client.get("/api/loans"))
    assert v["income"] == 5000 and v["share"] == 10.0 and v["end_date"] == "2027-05-10"
    sched = {r["month"]: r["total"] for r in v["schedule"]}
    assert sched["2026-12-01"] == sched["2027-05-01"] == 500 and sched["2027-06-01"] == 0
    assert v["reliefs"] == [{"id": lid, "name": "Consignado", "amount": 500, "last": "2027-05-10", "from_month": "2027-06-01"}]

    s = ok(client.get("/api/loans/simulate", params={"on": "2027-02-01", "ids": str(lid), "months": 12}))
    q = s["loans"][0]
    # dez e jan saem normalmente; a quitação cobre fev..mai
    assert q["installments"] == 4 and q["before"] == 2 and q["before_total"] == 1000 and q["total_left"] == 2000
    assert 1880 < s["value"] < 2000 and s["savings"] == round(2000 - s["value"], 2)
    assert s["relief"] == 500 and s["relief_from"] == "2027-02-01" and s["payback_months"] == 4
    rows = {r["month"]: r for r in s["months"]}
    assert rows["2027-01-01"]["depois"] == rows["2027-01-01"]["antes"]
    assert round(rows["2027-02-01"]["depois"] - rows["2027-02-01"]["antes"], 2) == round(500 - s["value"], 2)
    assert round(rows["2027-05-01"]["depois"] - rows["2027-05-01"]["antes"], 2) == s["savings"]
    assert s["lowest"] == min(r["depois"] for r in s["months"])
    # o preview do empréstimo usa a mesma regra
    p = ok(client.get(f"/api/loans/{lid}/payoff", params={"on": "2027-02-01"}))
    assert p["value"] == s["value"] and p["installments"] == 4
    assert client.get("/api/loans/simulate", params={"on": "2026-11-01"}).status_code == 400
    assert ok(client.get("/api/loans/simulate", params={"on": "2026-11-20"}))["value"] > s["value"]  # sem ids: todos

    # registrar a quitação agendada: dez e jan continuam, o resto vira um pagamento em 01/02
    ok(client.post(f"/api/loans/{lid}/payoff", json={"date": "2027-02-01"}))
    x = ok(client.get("/api/loans"))["loans"][0]
    assert x["remaining"] == 2 and x["payoff"] == {"date": "2027-02-01", "amount": s["value"], "paid": False}
    pending = sorted(t["date"] for t in items(client, q="Consignado")["items"] if t["status"] != "pago")
    assert pending == ["2026-12-10", "2027-01-10", "2027-02-01"]
