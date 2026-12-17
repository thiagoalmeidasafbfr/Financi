"""Backup completo: baixar, apagar tudo, restaurar e ter exatamente os mesmos dados de volta."""
import gzip
import json

from tests.conftest import account, card, cat, ok, tx


def build(client):
    p = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    bank = account(client, name="Banco", opening_balance=1500.55, owner_id=p)
    visa = card(client, name="Visa", payment_account_id=bank)
    sub = ok(client.post("/api/categories", json={"name": "Feira", "kind": "despesa", "parent_id": cat(client, "Alimentação")}), 201)["id"]
    tx(client, account_id=bank, kind="receita", amount=5000, description="Salário", date="2026-11-05")
    tx(client, account_id=bank, amount=1300, description="Aluguel", date="2026-11-10", repeat={"frequency": "mensal"})
    tx(client, account_id=visa, amount=600, description="Geladeira", date="2026-11-02", installments=3)
    tx(client, account_id=bank, amount=87.3, description="Feira da semana", date="2026-11-14", category_id=sub)
    ok(client.put("/api/budgets", json={"category_id": cat(client, "Alimentação"), "amount": 900}))
    g = ok(client.post("/api/goals", json={"name": "Reserva", "target": 10000, "target_date": "2027-11-15"}), 201)["id"]
    ok(client.post(f"/api/goals/{g}/contributions", json={"amount": 250, "date": "2026-11-12"}), 201)
    ok(client.put("/api/profile", json={"name": "Ana"}))
    return bank


def state(client):
    """Tudo o que a pessoa vê, para comparar antes e depois."""
    return {
        "accounts": ok(client.get("/api/accounts")),
        "people": ok(client.get("/api/people")),
        "categories": ok(client.get("/api/categories")),
        "transactions": ok(client.get("/api/transactions", params={"limit": 2000}))["items"],
        "budgets": ok(client.get("/api/budgets", params={"month": "2026-11-01"})),
        "goals": ok(client.get("/api/goals")),
        "profile": ok(client.get("/api/profile"))["name"],
        "dashboard": ok(client.get("/api/dashboard")),
    }


def test_backup_and_restore_round_trip(client):
    bank = build(client)
    before = state(client)
    r = client.get("/api/backup")
    assert r.status_code == 200 and 'filename="financi-backup-2026-11-15.json"' in r.headers["content-disposition"]
    data = r.json()
    assert data["app"] == "financi" and data["format"] == 1 and data["exported_at"] == "2026-11-15"
    assert data["counts"]["contas"] == 2 and data["counts"]["metas"] == 1 and "fin_passkeys" not in data["tables"]
    assert ok(client.get("/api/backup/counts")) == data["counts"]

    ok(client.post("/api/reset", json={"confirmation": "APAGAR"}))
    assert ok(client.get("/api/accounts")) == []

    raw = json.dumps(data).encode()
    r = client.post("/api/backup/restore", files={"file": ("b.json", raw, "application/json")}, data={"confirmation": "errado"})
    assert r.status_code == 400 and "RESTAURAR" in r.json()["detail"]
    # o aparelho manda compactado (gzip); o servidor aceita os dois
    restored = ok(client.post("/api/backup/restore", files={"file": ("b.json.gz", gzip.compress(raw), "application/gzip")},
                              data={"confirmation": "restaurar"}))["restored"]
    assert restored == data["counts"]
    assert state(client) == before

    # depois de restaurar, novos cadastros seguem normalmente (os ids não colidem)
    tx(client, account_id=bank, amount=10, description="Depois do backup", date="2026-11-15")
    assert ok(client.post("/api/people", json={"name": "Beto"}), 201)["id"] > max(p["id"] for p in before["people"])


def test_restore_rejects_other_files(client):
    def send(content):
        return client.post("/api/backup/restore", files={"file": ("x.json", content, "application/json")},
                           data={"confirmation": "RESTAURAR"})

    assert "não é um backup" in send(b"nada").json()["detail"]
    assert "não é um backup" in send(json.dumps({"app": "outro"}).encode()).json()["detail"]
    assert "versão" in send(json.dumps({"app": "financi", "format": 99, "tables": {}}).encode()).json()["detail"]
    bad = {"app": "financi", "format": 1, "tables": {"fin_hackers": {"columns": [], "rows": []}}}
    assert "desconhecida" in send(json.dumps(bad).encode()).json()["detail"]
    bad = {"app": "financi", "format": 1, "tables": {"fin_people": {"columns": ["id", "senha"], "rows": [[1, "x"]]}}}
    assert "desconhecidos" in send(json.dumps(bad).encode()).json()["detail"]
    bad = {"app": "financi", "format": 1, "tables": {"fin_people": {"columns": ["id", "name"], "rows": [[1]]}}}
    assert "danificado" in send(json.dumps(bad).encode()).json()["detail"]
    assert "compactado" in send(b"\x1f\x8b\x08\x00quebrado").json()["detail"]


def test_failed_restore_changes_nothing(client):
    account(client, name="Fica")
    bad = {"app": "financi", "format": 1, "tables": {
        "fin_people": {"columns": ["id", "name"], "rows": [[1, "Ana"]]},
        "fin_accounts": {"columns": ["id", "name", "kind", "opening_balance"], "rows": [[1, "X", "corrente", "não é número"]]}}}
    r = client.post("/api/backup/restore", files={"file": ("x.json", json.dumps(bad).encode(), "application/json")},
                    data={"confirmation": "RESTAURAR"})
    assert r.status_code == 400 and "inválido" in r.json()["detail"]
    assert [a["name"] for a in ok(client.get("/api/accounts"))] == ["Fica"]
