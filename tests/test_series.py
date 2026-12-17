"""Recorrências e parcelamentos: geração, horizonte, editar/excluir “só esta”, “esta e as próximas” e “todas”."""
from datetime import date

from app.core import dates
from app.services import series
from tests.conftest import account, balance, cat, items, ok, tx


def occ(client, q):
    return sorted(items(client, q=q)["items"], key=lambda t: t["date"])


def test_open_recurrence_generates_12_months_and_extends(client):
    a = account(client)
    tx(client, account_id=a, kind="receita", amount=8000, description="Salário", date="2026-11-05",
       repeat={"frequency": "mensal"}, category_id=cat(client, "Salário"))
    got = occ(client, "Salário")
    assert got[0]["date"] == "2026-11-05" and got[0]["status"] == "pago" and got[-1]["date"] == "2027-11-05"
    assert len(got) == 13 and all(t["status"] == "pendente" for t in got[1:])
    dates.freeze(date(2027, 2, 10))  # o tempo passa: a série estende sozinha
    series.reset_refresh()
    got = occ(client, "Salário")
    assert got[-1]["date"] == "2028-02-05" and len(got) == 16
    s = ok(client.get("/api/series"))[0]
    assert s["remaining"] is None and s["next_date"] == "2026-12-05"  # as de dez/jan seguem pendentes (atrasadas)


def test_month_end_and_weekly(client):
    a = account(client)
    tx(client, account_id=a, amount=50, description="Fim do mês", date="2027-01-31", repeat={"frequency": "mensal", "count": 3})
    assert [t["date"] for t in occ(client, "Fim do mês")] == ["2027-01-31", "2027-02-28", "2027-03-31"]
    tx(client, account_id=a, amount=20, description="Feira", date="2026-11-16", repeat={"frequency": "semanal", "until": "2026-12-07"})
    assert [t["date"] for t in occ(client, "Feira")] == ["2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07"]


def test_edit_scopes(client):
    a = account(client)
    tx(client, account_id=a, amount=100, description="Academia", date="2026-12-10", repeat={"frequency": "mensal", "count": 6})
    o = occ(client, "Academia")
    ok(client.put(f"/api/transactions/{o[1]['id']}", json={"amount": 120}, params={"scope": "one"}))
    assert [-t["amount"] for t in occ(client, "Academia")] == [100, 120, 100, 100, 100, 100]
    ok(client.put(f"/api/transactions/{o[3]['id']}", json={"amount": 150, "description": "Academia nova"},
                  params={"scope": "next"}))
    got = occ(client, "Academia")
    assert [-t["amount"] for t in got] == [100, 120, 100, 150, 150, 150]
    assert [t["description"] for t in got][2:4] == ["Academia", "Academia nova"]
    # mudar o dia em "todas": as pendentes vão para o novo dia
    ok(client.put(f"/api/transactions/{o[0]['id']}", json={"date": "2026-12-15", "category_id": cat(client, "Academia")},
                  params={"scope": "all"}))
    got = occ(client, "Academia")
    assert [t["date"][-2:] for t in got] == ["15"] * 6 and all(t["category"] == "Academia" for t in got)
    s = next(x for x in ok(client.get("/api/series")) if x["description"].startswith("Academia"))
    assert s["day"] == 15 and s["amount"] == 150


def test_paid_occurrences_are_history(client):
    a = account(client, opening_balance=1000)
    tx(client, account_id=a, amount=100, description="Aluguel", date="2026-10-10", repeat={"frequency": "mensal"})
    o = occ(client, "Aluguel")
    assert o[0]["status"] == "pago" and o[1]["status"] == "atrasado"  # novembro já venceu e não foi pago
    ok(client.put(f"/api/transactions/{o[1]['id']}", json={"amount": 130}, params={"scope": "all"}))
    got = occ(client, "Aluguel")
    assert -got[0]["amount"] == 100 and all(-t["amount"] == 130 for t in got[1:])  # a paga não muda
    assert balance(client, a) == 900


def test_delete_scopes(client):
    a = account(client)
    tx(client, account_id=a, amount=10, description="Revista", date="2026-12-01", repeat={"frequency": "mensal", "count": 5})
    o = occ(client, "Revista")
    ok(client.delete(f"/api/transactions/{o[1]['id']}", params={"scope": "one"}))
    assert len(occ(client, "Revista")) == 4
    ok(client.delete(f"/api/transactions/{o[3]['id']}", params={"scope": "next"}))
    assert [t["date"] for t in occ(client, "Revista")] == ["2026-12-01", "2027-02-01"]
    s = ok(client.get("/api/series"))[0]
    assert s["end_date"] == "2027-02-28"
    ok(client.delete(f"/api/transactions/{o[0]['id']}", params={"scope": "all"}))
    assert occ(client, "Revista") == [] and ok(client.get("/api/series")) == []


def test_series_screen_edit_and_end(client):
    a = account(client)
    tx(client, account_id=a, amount=89.9, description="Internet", date="2026-11-20", repeat={"frequency": "mensal"})
    s = ok(client.get("/api/series"))[0]
    r = ok(client.put(f"/api/series/{s['id']}", json={"amount": 99.9}))
    assert r["amount"] == 99.9
    assert all(-t["amount"] == 99.9 for t in occ(client, "Internet"))
    ok(client.post(f"/api/series/{s['id']}/end", json={"from_date": "2027-03-01"}))
    assert occ(client, "Internet")[-1]["date"] == "2027-02-20"
    series.reset_refresh()
    dates.freeze(date(2027, 6, 1))
    assert occ(client, "Internet")[-1]["date"] == "2027-02-20"  # encerrada: não gera mais


def test_installments_on_account_are_pending(client):
    a = account(client, opening_balance=1000)
    tx(client, account_id=a, amount=600, description="Carnê", date="2026-11-10", installments=3, paid=True)
    o = occ(client, "Carnê")
    assert [t["status"] for t in o] == ["pago", "pendente", "pendente"] and balance(client, a) == 800
    s = ok(client.get("/api/series", params={"kind": "parcelado"}))[0]
    assert s["remaining"] == 2 and s["remaining_amount"] == 400 and s["paid"] == 1
