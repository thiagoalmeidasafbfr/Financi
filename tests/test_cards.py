"""Cartões: em que fatura cai cada compra, parcelas, limite, situação das faturas e pagamento."""
from datetime import date

from app.services.cards import invoice_dates, invoice_month
from tests.conftest import account, card, items, ok, tx


def test_invoice_rules():
    assert invoice_month(date(2026, 11, 5), 5) == date(2026, 11, 1)  # no dia do fechamento: fatura do mês
    assert invoice_month(date(2026, 11, 6), 5) == date(2026, 12, 1)
    assert invoice_month(date(2026, 1, 31), 30) == date(2026, 2, 1)
    assert invoice_month(date(2026, 2, 28), 30) == date(2026, 2, 1)  # fevereiro fecha no último dia
    assert invoice_dates(date(2026, 11, 1), 5, 12) == (date(2026, 11, 5), date(2026, 11, 12))
    assert invoice_dates(date(2026, 11, 1), 25, 5) == (date(2026, 11, 25), date(2026, 12, 5))  # vence no mês seguinte


def cards_view(client):
    return {c["account_id"]: c for c in ok(client.get("/api/cards"))}


def test_purchase_installments_and_limit(client):
    c = card(client, credit_limit=3000)
    tx(client, account_id=c, amount=200, description="Mercado", date="2026-11-03")  # fatura de novembro (fechou dia 5)
    tx(client, account_id=c, amount=900, description="Geladeira", date="2026-11-10", installments=3)  # dez, jan, fev
    v = cards_view(client)[c]
    assert v["limit_used"] == 1100 and v["limit_available"] == 1900  # parcelas futuras já ocupam o limite
    assert v["current"]["month"] == "2026-12-01" and v["current"]["total"] == 300 and v["current"]["status"] == "aberta"
    assert [i["status"] for i in v["to_pay"]] == ["vencida"] and v["to_pay"][0]["remaining"] == 200
    assert [(i["month"], i["total"]) for i in v["upcoming"]] == [("2027-01-01", 300), ("2027-02-01", 300)]
    # competência: cada parcela conta no mês dela
    assert items(client, start="2027-01-01", end="2027-01-31")["totals"]["despesas"] == 300
    parcels = items(client, q="Geladeira")["items"]
    assert sorted((p["installment_n"], p["installment_total"]) for p in parcels) == [(1, 3), (2, 3), (3, 3)]
    assert all(p["status"] == "pago" for p in parcels)


def test_installment_cents_go_to_last(client):
    c = card(client)
    tx(client, account_id=c, amount=100, description="Curso", date="2026-11-10", installments=3)
    amounts = sorted((p["installment_n"], p["amount"]) for p in items(client, q="Curso")["items"])
    assert amounts == [(1, -33.33), (2, -33.33), (3, -33.34)]


def test_closed_unpaid_invoice_stays_owed(client):
    """Regressão: fatura fechada e não paga sumia do limite e da projeção."""
    a = account(client, opening_balance=3000)
    c = card(client, credit_limit=5000)
    tx(client, account_id=c, amount=1000, description="Compra", date="2026-11-02")
    v = cards_view(client)[c]
    assert v["limit_available"] == 4000 and v["to_pay"][0]["status"] == "vencida"
    proj = ok(client.get("/api/reports/projection", params={"months": 2}))
    assert proj["saldo_atual"] == 3000
    assert proj["months"][0]["faturas"] == 1000 and proj["months"][0]["fim"] == 2000
    dash = ok(client.get("/api/dashboard"))
    assert dash["disponivel"] == 2000 and dash["faturas_proximas"][0]["remaining"] == 1000
    assert a


def test_pay_invoice_full_partial_and_scheduled(client):
    a = account(client, opening_balance=5000)
    c = card(client)
    tx(client, account_id=c, amount=600, description="A", date="2026-11-02")
    tx(client, account_id=c, amount=400, description="B", date="2026-11-12")  # dezembro
    nov, dec = sorted(ok(client.get(f"/api/cards/{c}/invoices")), key=lambda i: i["month"])
    r = ok(client.post(f"/api/invoices/{nov['id']}/pay", json={"account_id": a, "amount": 250}))
    assert r["paid"] == 250 and r["remaining"] == 350 and r["status"] == "vencida"
    r = ok(client.post(f"/api/invoices/{nov['id']}/pay", json={"account_id": a}))  # o restante
    assert r["remaining"] == 0 and r["status"] == "paga"
    assert next(x for x in client.get("/api/accounts").json() if x["id"] == a)["balance"] == 4400
    assert cards_view(client)[c]["limit_used"] == 400
    # agendado: fica pendente na conta, a fatura mostra o agendamento e a projeção não conta duas vezes
    r = ok(client.post(f"/api/invoices/{dec['id']}/pay", json={"account_id": a, "paid": False, "date": "2026-12-12"}))
    assert r["scheduled"] == 400 and r["remaining"] == 400
    proj = ok(client.get("/api/reports/projection", params={"months": 2}))["months"]
    assert proj[0]["faturas"] == 0 and proj[0]["saidas"] == 0 and proj[1]["faturas"] == 400
    pending = items(client, account_id=a, status="pendente")["items"][0]
    ok(client.post(f"/api/transactions/{pending['id']}/pay", json={}))
    assert ok(client.get(f"/api/invoices/{dec['id']}"))["status"] == "paga"
    r = client.post(f"/api/invoices/{dec['id']}/pay", json={"account_id": c})
    assert r.status_code == 400 and "corrente" in r.json()["detail"]


def test_invoice_detail_and_refund(client):
    c = card(client)
    tx(client, account_id=c, amount=300, description="Tênis", date="2026-11-12")
    tx(client, account_id=c, kind="receita", amount=50, description="Estorno", date="2026-11-13")
    inv = ok(client.get(f"/api/cards/{c}/invoices"))[0]
    detail = ok(client.get(f"/api/invoices/{inv['id']}"))
    assert detail["total"] == 250 and len(detail["items"]) == 2


def test_card_needs_days_and_reconfigure(client):
    r = client.post("/api/accounts", json={"name": "Sem dias", "kind": "cartao"})
    assert r.status_code == 400 and "fechamento" in r.json()["detail"]
    c = card(client, closing_day=5, due_day=12)
    tx(client, account_id=c, amount=100, description="X", date="2026-12-10")  # vai para a fatura de janeiro
    assert ok(client.get(f"/api/cards/{c}/invoices"))[0]["month"] == "2027-01-01"
    ok(client.put(f"/api/accounts/{c}", json={"closing_day": 20, "due_day": 28}))
    invs = ok(client.get(f"/api/cards/{c}/invoices"))
    assert [(i["month"], i["closing_date"], i["due_date"]) for i in invs] == [("2026-12-01", "2026-12-20", "2026-12-28")]


def test_card_recurring_charge_posts_on_date(client):
    from app.core import dates
    from app.services import series
    c = card(client)
    tx(client, account_id=c, amount=39.9, description="Streaming", date="2026-11-14", repeat={"frequency": "mensal", "count": 3})
    occ = sorted(items(client, q="Streaming")["items"], key=lambda t: t["date"])
    assert [t["status"] for t in occ] == ["pago", "pendente", "pendente"]
    assert cards_view(client)[c]["limit_used"] == 39.9  # a cobrança futura ainda não ocupa o limite
    v = cards_view(client)[c]
    assert v["current"]["total"] == 39.9 and v["upcoming"][0]["total"] == 39.9  # mas já aparece na fatura seguinte
    dates.freeze(date(2026, 12, 20))
    series.reset_refresh()
    occ = sorted(items(client, q="Streaming")["items"], key=lambda t: t["date"])
    assert [t["status"] for t in occ] == ["pago", "pago", "pendente"]
