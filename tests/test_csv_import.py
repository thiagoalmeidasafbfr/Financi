"""Extratos e faturas em CSV: formatos dos bancos, pré-visualização, importação (mesmo caminho do OFX) e desfazer."""
import json

import pytest

from app.integrations.csvstatement import CSVError, parse_csv, parse_date, parse_number
from tests.conftest import account, balance, card, cat, items, ok, tx

NUBANK_CONTA = """Data,Valor,Identificador,Descrição
01/10/2026,-50.00,6512a-11,Compra no débito - Padaria Pão Bom
02/10/2026,8000.00,6512a-12,Transferência recebida pelo Pix - EMPRESA X
02/10/2026,-1200.50,6512a-13,Transferência enviada pelo Pix - Imobiliária
"""
NUBANK_CARTAO = """date,title,amount
2026-10-03,Uber *Trip,23.90
2026-10-05,Mercado Livre - Parcela 2/5,100.00
2026-10-10,Pagamento recebido,-1500.00
2026-10-12,Netflix.com,55.90
"""
ITAU = """data;lançamento;ag./origem;valor;saldos
30/09/2026;SALDO ANTERIOR;;;1.000,00
01/10/2026;PIX TRANSF FULANO01/10;;-150,00;
01/10/2026;SALDO TOTAL DISPONÍVEL DIA;;;850,00
05/10/2026;REMUNERACAO/SALARIO;;5.000,00;
06/10/2026;TAR PACOTE ITAU;;-45,00;
06/10/2026;S A L D O;;5.805,00;
"""
INTER = """Extrato Conta Corrente
Conta ;12345678
Período ;01/10/2026 a 31/10/2026

Data Lançamento;Histórico;Descrição;Valor;Saldo
31/10/2026;Pix enviado ;Fulano de Tal;-45,90;2.954,10
30/10/2026;Pix recebido;Beltrano;1.000,00;3.000,00
29/10/2026;Compra no débito;Padaria;-12,00;2.000,00
"""
BB = """Data;Histórico;Documento;Crédito (R$);Débito (R$);Saldo (R$)
01/10/2026;Pix - Recebido;123;500,00;;1.500,00
02/10/2026;Pagamento de Boleto;124;;200,00;1.300,00
"""
TIPO = 'Data,Descricao,Valor,Tipo\n10/03/2026,Aluguel,"2.000,00",D\n11/03/2026,Salario,"6.500,00",C\n'
SEM_CABECALHO = "05/10/2026;MERCADO;-87,40\n06/10/2026;SALARIO;5000,00\n"
DATAS_EUA = "Date,Description,Amount\n10/13/2026,Coffee,-4.50\n10/14/2026,Refund,10.00\n"


@pytest.mark.parametrize("text, expected, bal", [
    (NUBANK_CONTA, [("2026-10-01", -50.0, "Compra no débito - Padaria Pão Bom"), ("2026-10-02", 8000.0, None),
                    ("2026-10-02", -1200.5, None)], None),
    (NUBANK_CARTAO, [("2026-10-03", 23.9, "Uber *Trip"), ("2026-10-05", 100.0, None), ("2026-10-10", -1500.0, None),
                     ("2026-10-12", 55.9, None)], None),
    (ITAU, [("2026-10-01", -150.0, "PIX TRANSF FULANO01/10"), ("2026-10-05", 5000.0, None), ("2026-10-06", -45.0, None)],
     (5805.0, "2026-10-06")),
    (INTER, [("2026-10-31", -45.9, "Pix enviado - Fulano de Tal"), ("2026-10-30", 1000.0, "Pix recebido - Beltrano"),
             ("2026-10-29", -12.0, None)], (2954.1, "2026-10-31")),
    (BB, [("2026-10-01", 500.0, "Pix - Recebido"), ("2026-10-02", -200.0, None)], (1300.0, "2026-10-02")),
    (TIPO, [("2026-03-10", -2000.0, "Aluguel"), ("2026-03-11", 6500.0, None)], None),
    (SEM_CABECALHO, [("2026-10-05", -87.4, "MERCADO"), ("2026-10-06", 5000.0, None)], None),
    (DATAS_EUA, [("2026-10-13", -4.5, "Coffee"), ("2026-10-14", 10.0, None)], None),
], ids=["nubank-conta", "nubank-cartao", "itau-linhas-de-saldo", "inter-preambulo", "credito-debito", "tipo-dc",
        "sem-cabecalho", "datas-eua"])
def test_bank_layouts(text, expected, bal):
    st = parse_csv(text.encode("cp1252"))  # cp1252 e UTF-8 são aceitos
    got = [(t.date.isoformat(), t.amount, t.description) for t in st.transactions]
    assert [(d, a) for d, a, _ in got] == [(d, a) for d, a, _ in expected]
    assert all(e[2] is None or e[2] == g[2] for e, g in zip(expected, got, strict=True))
    assert (st.balance, st.balance_date.isoformat() if st.balance_date else None) == (bal or (None, None))
    assert len({t.dedupe_key for t in st.transactions}) == len(st.transactions)


def test_values_dates_and_errors():
    assert parse_number("R$ -1.234,56") == -1234.56 and parse_number("(12,00)") == -12.0
    assert parse_number("12,00 D") == -12.0 and parse_number("12,00 C") == 12.0 and parse_number("1.234", ",") == 1234.0
    assert parse_number("abc") is None and parse_number("") is None
    assert parse_date("05/10/26").isoformat() == "2026-10-05" and parse_date("2026-10-05 14:30:00").isoformat() == "2026-10-05"
    assert parse_date("31/02/2026") is None
    utf8 = parse_csv(NUBANK_CONTA.encode("utf-8-sig")).transactions[0].description
    assert utf8 == "Compra no débito - Padaria Pão Bom"
    with pytest.raises(CSVError, match="data e um valor"):
        parse_csv(b"nome;idade\nana;30\n")
    with pytest.raises(CSVError, match="OFX"):
        parse_csv(b"OFXHEADER:100\n<OFX><BANKMSGSRSV1></BANKMSGSRSV1></OFX>")


def send(client, path, text, **form):
    data = {k: (json.dumps(v) if isinstance(v, dict) else str(v).lower() if isinstance(v, bool) else str(v))
            for k, v in form.items()}
    return client.post(f"/api/imports/csv{path}", files={"file": ("extrato.csv", text.encode("cp1252"), "text/csv")}, data=data)


def test_checking_account_csv(client):
    a = account(client, "Itaú")
    p = ok(send(client, "/preview", ITAU, account_id=a))
    assert p["total"] == 3 and p["skipped"] == 3 and not p["invert"] and p["balance"] == 5805.0
    assert p["headers"][:2] == ["data", "lançamento"] and p["columns"]["amount"] == 3
    assert (p["entradas"], p["saidas"]) == (5000.0, 195.0) and p["rows"][0]["amount"] == -150.0
    assert ok(client.get("/api/imports")) == []  # pré-visualizar não grava nada

    r = ok(send(client, "", ITAU, account_id=a))
    assert r["new"] == 3 and r["account"]["id"] == a and r["by_rule"] >= 1
    assert balance(client, a) == 5805.0  # alinhado ao último saldo do arquivo
    got = {t["description"]: t for t in items(client, account_id=a, period="tudo")["items"]}
    assert got["REMUNERACAO/SALARIO"]["category"] == "Salário" and got["TAR PACOTE ITAU"]["status"] == "pago"
    again = ok(send(client, "", ITAU, account_id=a))
    assert again["new"] == 0 and again["duplicates"] == 3
    hist = ok(client.get("/api/imports"))
    assert [b["kind"] for b in hist] == ["csv", "csv"] and hist[1]["filename"] == "extrato.csv"


def test_manual_entries_are_reconciled_and_undo(client):
    a = account(client, "Nubank")
    rent = tx(client, account_id=a, amount=1200.5, description="Aluguel", date="2026-10-02", paid=False,
              category_id=cat(client, "Aluguel"))["items"][0]
    r = ok(send(client, "", NUBANK_CONTA, account_id=a, use_balance=False))
    assert r["matched"] == 1 and r["new"] == 2
    now = next(t for t in items(client, account_id=a, period="tudo")["items"] if t["id"] == rent["id"])
    assert now["status"] == "pago" and now["description"] == "Aluguel"
    assert balance(client, a) == round(8000 - 50 - 1200.5, 2)
    assert ok(client.delete(f"/api/imports/{r['import_id']}")) == {"removed": 2, "restored": 1}
    assert items(client, account_id=a, period="tudo")["count"] == 1 and balance(client, a) == 0


def test_card_csv_with_positive_purchases(client):
    c = card(client, "Roxinho", closing_day=5, due_day=12)
    p = ok(send(client, "/preview", NUBANK_CARTAO, account_id=c))
    assert p["suggest_invert"] and p["invert"] and p["rows"][0]["amount"] == -23.9 and p["saidas"] == 179.8
    assert not ok(send(client, "/preview", NUBANK_CARTAO, account_id=c, invert=False))["invert"]

    r = ok(send(client, "", NUBANK_CARTAO, account_id=c, invert=True))
    assert r["new"] == 4
    got = {t["description"]: t for t in items(client, account_id=c, period="tudo")["items"]}
    assert got["Uber *Trip"]["amount"] == -23.9 and got["Uber *Trip"]["invoice_month"] == "2026-10-01"
    assert got["Netflix.com"]["invoice_month"] == "2026-11-01"  # depois do fechamento (dia 5): fatura seguinte
    assert got["Pagamento recebido"]["amount"] == 1500.0
    # parcela 2/5 da fatura: as parcelas 3 a 5 já ficam lançadas nas próximas faturas
    ml = sorted(items(client, account_id=c, period="tudo", q="Mercado Livre")["items"], key=lambda t: t["installment_n"])
    assert [t["installment_n"] for t in ml] == [2, 3, 4, 5]


def test_columns_chosen_on_screen(client):
    a = account(client)
    text = "Quando;O quê;Quanto;Obs\n05/10/2026;Feira;-35,00;semanal\n06/10/2026;Pix;100,00;\n"
    auto = ok(send(client, "/preview", text, account_id=a))
    assert auto["columns"]["date"] == 0 and auto["columns"]["amount"] == 2
    cols = {"date": 0, "description": [1, 3], "amount": 2}
    p = ok(send(client, "/preview", text, account_id=a, columns=cols))
    assert p["rows"][0]["description"] == "Feira - semanal"
    ok(send(client, "", text, account_id=a, columns=cols))
    assert {t["description"] for t in items(client, account_id=a, period="tudo")["items"]} == {"Feira - semanal", "Pix"}
    bad = send(client, "/preview", text, account_id=a, columns={"date": 9, "amount": 2})
    assert bad.status_code == 400 and bad.json()["detail"] == "Coluna fora do arquivo"


def test_csv_needs_an_account(client):
    r = send(client, "", NUBANK_CONTA)
    assert r.status_code == 400 and "Escolha a conta" in r.json()["detail"]
    r = send(client, "", "nome;idade\nana;30\n", account_id=account(client))
    assert r.status_code == 400 and "data e um valor" in r.json()["detail"]
