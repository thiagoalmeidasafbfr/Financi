"""Importação OFX: duplicidade, regras, saldo do banco, parcelas, pagamento de fatura, conciliação e desfazer."""
import json
from types import SimpleNamespace

from sqlalchemy import select

from app.integrations.ofx import parse_amount, parse_ofx
from app.integrations.text import merchant_key, parse_installment
from app.models import Transaction
from app.services import categorize
from tests.conftest import account, balance, card, cat, items, ofx, ok, tx, upload


def test_parse_ofx_files():
    st = parse_ofx(ofx("conta_corrente.ofx"))
    assert not st.is_card and st.bank_id == "0341" and st.acct_id == "12345-6" and len(st.transactions) == 8
    assert st.balance == 3577.36 and st.balance_date.isoformat() == "2026-10-31"
    assert "Imobiliária São João" in st.transactions[1].description  # cp1252 e vírgula decimal
    assert st.transactions[2].dedupe_key != st.transactions[3].dedupe_key  # compras iguais no mesmo dia
    a, b = parse_ofx(ofx("cartao.ofx")), parse_ofx(ofx("cartao.ofx"))
    assert a.is_card and [t.dedupe_key for t in a.transactions] == [t.dedupe_key for t in b.transactions]
    assert parse_amount("1.234,56") == 1234.56 and parse_amount("-1,234.56") == -1234.56
    assert merchant_key("COMPRA CARTAO UBER *TRIP SAO PAULO 12/03") == "UBER TRIP SAO PAULO"
    assert parse_installment("LOJA ELETRO 02/06", is_card=True) == (2, 6)
    assert parse_installment("LOJA ELETRO 02/06", is_card=False) == (None, None)


def test_checking_statement(client):
    r = ok(upload(client, "conta_corrente.ofx"))
    assert r["account"]["created"] and r["account"]["kind"] == "corrente"
    assert r["new"] == 8 and r["duplicates"] == 0 and r["by_rule"] >= 4
    aid = r["account"]["id"]
    assert balance(client, aid) == 3577.36  # alinhado ao saldo informado pelo banco
    got = {t["description"]: t for t in items(client)["items"]}
    assert got["REMUNERACAO/SALARIO EMPRESA X"]["category"] == "Salário"
    assert got["PAGTO FATURA CARTAO"]["kind"] == "transferencia"
    assert got["TARIFA PACOTE SERVICOS"]["category"] == "Tarifas bancárias"
    again = ok(upload(client, "conta_corrente.ofx"))
    assert again["new"] == 0 and again["duplicates"] == 8 and again["account"]["id"] == aid


def test_card_statement_installments_and_payment(client):
    r = ok(upload(client, "cartao.ofx"))
    cid = r["account"]["id"]
    assert r["account"]["kind"] == "cartao" and r["check_card_days"]
    acc = next(a for a in client.get("/api/accounts").json() if a["id"] == cid)
    assert (acc["closing_day"], acc["due_day"]) == (25, 4)
    # parcelas que ainda vão cair: 4..10 da compra no Mercado Livre e 3..6 da loja
    ml = sorted(items(client, q="MERCADOLIVRE")["items"], key=lambda t: t["installment_n"])
    assert [t["installment_n"] for t in ml] == list(range(3, 11)) and ml[-1]["date"] == "2027-05-01"
    assert len(items(client, q="LOJA ELETRO")["items"]) == 5
    inv = ok(client.get(f"/api/cards/{cid}/invoices"))
    october = next(i for i in inv if i["month"] == "2026-10-01")
    # o pagamento de 11/10 quitou uma fatura anterior ao histórico: não abate a de outubro
    assert october["total"] == 780.45 and october["paid"] == 0 and october["status"] == "vencida"
    view = next(c for c in ok(client.get("/api/cards")) if c["account_id"] == cid)
    assert view["limit_used"] == 780.45 + 7 * 150 + 4 * 300
    # o extrato da conta traz o outro lado do pagamento: vira uma transferência só
    ok(upload(client, "conta_corrente.ofx"))
    pays = items(client, q="PAG")["items"]
    pair = [t for t in pays if t["kind"] == "transferencia" and abs(t["amount"]) == 2758.34]
    assert len(pair) == 2 and pair[0]["transfer_id"] == pair[1]["transfer_id"]
    assert items(client, start="2026-10-01", end="2026-10-31")["totals"]["despesas"] == round(
        780.45 + 1300 + 23.9 * 2 + 45 + 87.5 + 350, 2)


def test_reconciles_planned_and_manual_entries(client):
    """Regressão: conta paga por PIX não pode contar duas vezes (prevista + extrato)."""
    a = account(client, "Itaú")
    rent = tx(client, account_id=a, amount=1300, description="Aluguel", date="2026-10-05", paid=False,
              category_id=cat(client, "Aluguel"))["items"][0]
    uber = tx(client, account_id=a, amount=23.9, description="Uber", date="2026-10-07")["items"][0]
    r = ok(upload(client, "conta_corrente.ofx", account_id=a))
    assert r["matched"] == 2 and r["new"] == 6
    got = items(client, account_id=a)
    rent_now = next(t for t in got["items"] if t["id"] == rent["id"])
    assert rent_now["status"] == "pago" and rent_now["paid_at"] == "2026-10-06" and rent_now["description"] == "Aluguel"
    assert got["count"] == 8 and balance(client, a) == 3577.36
    # desfazer: o que foi conciliado volta a ser como era; o resto sai
    imports = ok(client.get("/api/imports"))
    assert ok(client.delete(f"/api/imports/{imports[0]['id']}")) == {"removed": 6, "restored": 2}
    after = {t["id"]: t for t in items(client, account_id=a)["items"]}
    assert set(after) == {rent["id"], uber["id"]} and after[rent["id"]]["status"] == "atrasado"
    assert after[uber["id"]]["status"] == "pago" and after[uber["id"]]["date"] == "2026-10-07"


def test_claims_installments_created_in_app(client):
    c = card(client, "Roxinho", closing_day=25, due_day=4)
    tx(client, account_id=c, amount=1500, description="Celular", date="2026-08-01", installments=10)
    ok(upload(client, "cartao.ofx", account_id=c))
    cel = items(client, q="Celular")["items"]
    assert len(cel) == 10  # a parcela 3/10 do extrato foi reconhecida, sem criar outra série
    third = next(t for t in cel if t["installment_n"] == 3)
    assert third["import_id"] is not None and items(client, q="MERCADOLIVRE")["count"] == 0


def test_wrong_file_and_kind(client):
    r = upload(client, "x.ofx", content=b"nada disso")
    assert r.status_code == 400 and "OFX" in r.json()["detail"]
    a = account(client)
    r = upload(client, "cartao.ofx", account_id=a)
    assert r.status_code == 400 and "cartão" in r.json()["detail"]


class FakeClient:
    """Imita client.beta.messages.create e responde uma categoria para todos."""

    def __init__(self, label):
        self.beta = self.messages = self
        self.label, self.calls = label, []

    def create(self, **kw):
        self.calls.append(kw)
        batch = json.loads(kw["messages"][0]["content"].split("Lançamentos (JSON):\n")[1].split("\n\nResponda")[0])
        text = json.dumps({"items": [{"i": it["i"], "category": self.label, "confidence": 0.95} for it in batch]})
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def test_ai_categorizes_leftovers_and_learns(client, db):
    ok(upload(client, "conta_corrente.ofx"))
    pending = list(db.scalars(select(Transaction).where(Transaction.category_id.is_(None),
                                                        Transaction.kind != "transferencia")))
    assert pending
    fake = FakeClient("Outros > Outros gastos")
    assert categorize.apply_ai(db, pending, client=fake) == len(pending)
    db.commit()
    assert "Outros > Outros gastos (despesa)" in fake.calls[0]["messages"][0]["content"]
    assert items(client, category_id=cat(client, "Outros gastos"))["count"] == len(pending)
    rules = ok(client.get("/api/rules"))
    assert any(r["source"] == "ia" for r in rules)


def test_manual_category_learns_rule(client):
    ok(upload(client, "conta_corrente.ofx"))
    loja = next(t for t in items(client)["items"] if t["description"].startswith("LOJA DO SEU ZE"))
    ok(client.put(f"/api/transactions/{loja['id']}", json={"category_id": cat(client, "Casa e utilidades")}))
    rules = {r["pattern"]: r for r in ok(client.get("/api/rules"))}
    assert rules[merchant_key(loja["description"])]["source"] == "aprendida"
    rid = ok(client.post("/api/rules", json={"pattern": "imobiliaria", "category_id": cat(client, "Aluguel")}), 201)["id"]
    assert ok(client.post("/api/rules/apply"))["changed"] == 1
    assert items(client, category_id=cat(client, "Aluguel"))["count"] == 1
    assert client.post("/api/rules", json={"pattern": "imobiliaria", "category_id": cat(client, "Aluguel")}).status_code == 400
    ok(client.delete(f"/api/rules/{rid}"), 204)
