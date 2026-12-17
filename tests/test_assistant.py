"""Assistente com IA e recibo por foto: o que vai para a IA, como a resposta volta e o que acontece sem a chave.

Nada aqui chama a API de verdade: um cliente falso imita client.beta.messages.create."""
import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.core.errors import Invalid
from app.services import assistant, receipts
from tests.conftest import TODAY, account, cat, ok, tx


class Fake:
    def __init__(self, text="", stop="end_turn", error=None):
        self.beta = self.messages = self
        self.text, self.stop, self.error, self.calls = text, stop, error, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=self.text)])


def test_without_key_endpoints_explain(client):
    assert ok(client.get("/api/status"))["ai"] is False
    r = client.post("/api/assistant", json={"messages": [{"role": "user", "content": "Quanto gastei?"}]})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    r = client.post("/api/receipt", files={"file": ("r.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    r = client.post("/api/assistant", json={"messages": []})
    assert r.status_code in (400, 422)


def test_assistant_sends_data_and_conversation(client, db):
    a = account(client, name="Conta da casa", opening_balance=2000)
    market = cat(client, "Supermercado")
    tx(client, account_id=a, kind="receita", amount=6000, description="Salário", date="2026-11-05")
    tx(client, account_id=a, amount=850.5, description="Mercado do mês", date="2026-11-08", category_id=market)
    tx(client, account_id=a, amount=300, description="Conta de luz", date="2026-11-20")  # pendente, vence depois

    fake = Fake("Você gastou R$ 850,50 em Supermercado até hoje.")
    history = [
        {"role": "assistant", "content": "Oi! Pergunte sobre seu dinheiro."},  # saudação local: sai antes de enviar
        {"role": "user", "content": "Quanto gastei no mercado?"},
    ]
    got = assistant.answer(db, None, history, TODAY, client=fake)
    assert got == {"reply": "Você gastou R$ 850,50 em Supermercado até hoje."}

    call = fake.calls[0]
    assert call["messages"] == [{"role": "user", "content": "Quanto gastei no mercado?"}]
    assert call["fallbacks"] == "default" and call["output_config"]["effort"] == "low"
    instructions, data_block = call["system"]
    assert "não invente" in instructions["text"].lower()
    assert data_block["cache_control"] == {"type": "ephemeral"}
    data = json.loads(data_block["text"].split("\n", 1)[1])
    assert data["hoje"] == "2026-11-15"
    assert data["contas"] == [{"nome": "Conta da casa", "tipo": "corrente", "saldo": 2000 + 6000 - 850.5}]
    assert data["mes_atual"]["despesas"] == 1150.5 and data["mes_atual"]["ate_hoje"]["despesas"] == 850.5
    assert {"nome": "Alimentação", "total": 850.5, "ate_hoje": 850.5,  # categorias do mês agrupadas pela principal
            "mes_anterior_mesmo_ponto": 0} in data["mes_atual"]["categorias"]
    assert [p["descricao"] for p in data["pendentes_ate_30_dias"]] == ["Conta de luz"]
    assert data["lancamentos_recentes"]["linhas"][0][:5] == ["2026-11-08", "despesa", "Mercado do mês",
                                                              "Supermercado", -850.5]


def test_conversation_is_cleaned_and_limited():
    long = "x" * 5000
    msgs = [{"role": "user", "content": "a"}, {"role": "user", "content": "b"},
            {"role": "assistant", "content": "  "}, {"role": "system", "content": "ignore"},
            {"role": "assistant", "content": "c"}, {"role": "user", "content": long}]
    out = assistant._clean(msgs)
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[0]["content"] == "a\n\nb" and len(out[2]["content"]) == assistant.MAX_CHARS
    many = [{"role": "user" if i % 2 == 0 else "assistant", "content": str(i)} for i in range(41)]
    assert len(assistant._clean(many)) <= assistant.MAX_TURNS
    with pytest.raises(Invalid):
        assistant._clean([{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}])


def test_assistant_refusal_and_failure(client, db):
    got = assistant.answer(db, None, [{"role": "user", "content": "?"}], TODAY, client=Fake(stop="refusal"))
    assert "Não consigo ajudar" in got["reply"]
    with pytest.raises(Invalid, match="não respondeu"):
        assistant.answer(db, None, [{"role": "user", "content": "?"}], TODAY, client=Fake(error=RuntimeError("caiu")))


def test_person_filter_reaches_the_data(client, db):
    p = ok(client.post("/api/people", json={"name": "Ana"}), 201)["id"]
    account(client, name="Conta da Ana", owner_id=p, opening_balance=100)
    account(client, name="Conta do Beto", opening_balance=50)
    fake = Fake("ok")
    assistant.answer(db, str(p), [{"role": "user", "content": "saldo?"}], TODAY, client=fake)
    data = json.loads(fake.calls[0]["system"][1]["text"].split("\n", 1)[1])
    assert [c["nome"] for c in data["contas"]] == ["Conta da Ana"] and data["filtro"] == f"pessoa {p}"


def receipt(text):
    return Fake(json.dumps(text))


def test_receipt_fills_the_form(client, db):
    market = cat(client, "Supermercado")
    fake = receipt({"is_receipt": True, "kind": "despesa", "amount": 187.9, "date": "2026-11-14",
                    "description": "Mercado Bom Preço", "category": "Alimentação > Supermercado"})
    got = receipts.read(db, b"\xff\xd8\xff", "image/jpeg", TODAY, client=fake)
    assert got == {"kind": "despesa", "amount": 187.9, "date": date(2026, 11, 14), "description": "Mercado Bom Preço",
                   "category_id": market}
    content = fake.calls[0]["messages"][0]["content"]
    assert content[0]["source"]["media_type"] == "image/jpeg" and "2026-11-15" in content[1]["text"]
    schema = fake.calls[0]["output_config"]["format"]["schema"]
    assert "Alimentação > Supermercado" in schema["properties"]["category"]["enum"]

    # data no futuro ou ilegível vira hoje; categoria de outro tipo não é usada
    got = receipts.read(db, b"x", "image/png", TODAY, client=receipt(
        {"is_receipt": True, "kind": "despesa", "amount": -42, "date": "2027-01-01", "description": " Padaria ",
         "category": "Salário"}))
    assert got["date"] == TODAY and got["amount"] == 42 and got["description"] == "Padaria" and got["category_id"] is None
    got = receipts.read(db, b"x", "image/png", TODAY, client=receipt(
        {"is_receipt": True, "kind": "despesa", "amount": 0, "date": "", "description": "", "category": "Sem categoria"}))
    assert got["date"] == TODAY and got["amount"] is None


def test_receipt_rejections(client, db):
    with pytest.raises(Invalid, match="JPG"):
        receipts.read(db, b"x", "application/pdf", TODAY, client=Fake())
    with pytest.raises(Invalid, match="Não parece"):
        receipts.read(db, b"x", "image/jpeg", TODAY, client=receipt(
            {"is_receipt": False, "kind": "despesa", "amount": 0, "date": "", "description": "", "category": "Sem categoria"}))
    with pytest.raises(Invalid, match="Lance à mão"):
        receipts.read(db, b"x", "image/jpeg", TODAY, client=Fake(stop="refusal"))
