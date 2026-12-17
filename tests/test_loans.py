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
