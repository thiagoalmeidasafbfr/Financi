"""Planilha de lançamentos: exportar no formato da importação, importar de volta (adicionar/atualizar) e prévia."""
import io
from datetime import date, datetime

from openpyxl import load_workbook

from app.models import Transaction
from tests.conftest import account, card, cat, items, ok, tx
from tests.test_sheet import send, workbook

HEADER = ["Data", "Descrição", "Tipo", "Categoria", "Valor (R$)", "Conta", "Pago", "Vencimento", "Parcelas", "Observação",
          "Código"]


def export(client, **params) -> bytes:
    r = client.get("/api/transactions/export.xlsx", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    return r.content


def rows(content: bytes) -> list[list]:
    ws = load_workbook(io.BytesIO(content))["Lançamentos"]
    day = lambda v: v.date() if isinstance(v, datetime) else v  # noqa: E731  (o Excel guarda data como data e hora)
    return [[day(v) for v in r] for r in ws.iter_rows(min_row=3, values_only=True) if any(v is not None for v in r)]


def rebuild(content: bytes, data: list[list]) -> bytes:
    """A mesma planilha exportada, com as linhas trocadas (como quem edita no Excel)."""
    wb = load_workbook(io.BytesIO(content))
    ws = wb["Lançamentos"]
    ws.delete_rows(3, ws.max_row)
    for r in data:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def preview(client, content: bytes, mode="adicionar"):
    return ok(client.post("/api/imports/sheet/preview", files={"file": ("l.xlsx", content)}, data={"mode": mode}))


def setup(client, db):
    itau = account(client, "Itaú", opening_balance=1000)
    nubank = card(client, "Nubank")
    tx(client, account_id=itau, description="Mercado", amount=300, date="2026-11-03", category_id=cat(client, "Supermercado"),
       notes="compra do mês")
    tx(client, account_id=itau, kind="receita", description="Salário", amount=8000, date="2026-11-05",
       category_id=cat(client, "Salário"))
    tx(client, account_id=itau, description="Luz", amount=180, date="2026-11-20", paid=False, due_date="2026-11-25")
    tx(client, account_id=nubank, description="Fone", amount=600, date="2026-11-10", installments=3)
    tx(client, account_id=itau, kind="transferencia", to_account_id=nubank, amount=100, date="2026-11-12", description="Fatura")
    back = tx(client, account_id=itau, description="Devolução loja", amount=50, date="2026-11-14")["items"][0]["id"]
    db.get(Transaction, back).amount = 50  # estorno: a despesa que volta
    db.commit()
    return itau, nubank


def test_export_uses_the_import_format(client, db):
    setup(client, db)
    content = export(client, start="2026-11-01", end="2026-11-30")
    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == ["Leia-me", "Listas", "Lançamentos"] and wb.active.title == "Lançamentos"
    assert [c.value for c in wb["Lançamentos"][1]] == HEADER
    template = load_workbook(io.BytesIO(client.get("/api/imports/template").content))
    assert [c.value for c in template["Lançamentos"][1]] == HEADER
    assert "Alimentação > Supermercado" in [c.value for c in template["Listas"]["A"]]
    data = {r[1]: r for r in rows(content)}
    assert "Fatura" not in data and "Pagamento de fatura" not in data  # transferência não entra
    m = data["Mercado"]
    assert m[:8] == [date(2026, 11, 3), "Mercado", "Despesa", "Alimentação > Supermercado", 300, "Itaú", "Sim", None]
    assert m[9] == "compra do mês" and m[10].split("-")[0].isdigit()
    assert data["Salário"][2:5] == ["Receita", "Salário", 8000]
    assert data["Luz"][6:8] == ["Não", date(2026, 11, 25)]
    assert data["Devolução loja"][2:5] == ["Estorno", None, 50]
    assert data["Fone"][5] == "Nubank" and data["Fone"][8] == "1/3" and data["Fone"][4] == 200
    assert wb["Leia-me"]["A3"].value.startswith("5 lançamentos de 01/11/2026 a 30/11/2026")


def test_reimport_adds_only_the_new_rows(client, db):
    setup(client, db)
    content = export(client)
    before = items(client)["count"]
    again = send(client, content)
    assert (again["lancamentos"], again["alterados"], again["atualizados"]) == (0, 0, 0)
    assert again["ignorados"] == len(rows(content)) and again["import_id"] is None and items(client)["count"] == before

    data = rows(content)
    mercado = next(r for r in data if r[1] == "Mercado")
    data += [
        [date(2026, 11, 15), "Farmácia", "Despesa", "Farmácia", 42.5, "Itaú", "Sim", None, None, None, None],
        mercado[:10] + [None],  # outra compra igual no mesmo dia (linha copiada, sem código): entra
        mercado[:10] + [mercado[10]],  # copiada com o código: também entra (a original já é a dona do código)
        [date(2026, 11, 15), "Café", "Despesa", "Padaria e café", 8, "Itaú", "Sim", None, None, None, None],
        [date(2026, 11, 15), "Café", "Despesa", "Padaria e café", 8, "Itaú", "Sim", None, None, None, None],
        [date(2026, 11, 15), "Para a poupança", "Transferência", None, 100, "Itaú", "Sim", None, None, None, None],
    ]
    edited = rebuild(content, data)
    p = preview(client, edited)
    assert p["previa"] and (p["lancamentos"], p["alterados"]) == (5, 0)
    assert [n["descricao"] for n in p["novos"]] == ["Farmácia", "Mercado", "Mercado", "Café", "Café"]
    assert p["novos"][0] == {"linha": f"Lançamentos, linha {len(rows(content)) + 3}", "data": "2026-11-15",
                             "descricao": "Farmácia", "tipo": "despesa", "valor": -42.5, "categoria": "Saúde > Farmácia",
                             "conta": "Itaú", "parcelas": None}
    assert any("transferência" in a for a in p["avisos"])
    assert items(client)["count"] == before  # a prévia não grava nada

    r = send(client, edited)
    assert r["lancamentos"] == 5 and r["import_id"]
    assert items(client, q="Mercado")["count"] == 3 and items(client, q="Café")["count"] == 2
    assert send(client, edited)["lancamentos"] == 0  # de novo: nada repete
    ok(client.delete(f"/api/imports/{r['import_id']}"))  # desfazer tira só o que entrou
    assert items(client)["count"] == before


def test_changed_rows_are_applied_only_when_asked(client, db):
    setup(client, db)
    poupanca = account(client, "Poupança")
    content = export(client)
    data = rows(content)
    for r in data:
        if r[1] == "Mercado":
            r[3], r[4] = "Restaurantes", 320
        if r[1] == "Luz":
            r[5], r[6], r[0] = "Poupança", "Sim", date(2026, 11, 14)
    edited = rebuild(content, data)

    r = send(client, edited)  # adicionar: mostra o que mudou e não mexe
    assert (r["lancamentos"], r["alterados"], r["atualizados"]) == (0, 2, 0)
    mudou = {m["descricao"]: m["mudou"] for m in r["mudancas"]}
    assert mudou["Mercado"] == ["valor: 300,00 → 320,00", "categoria: Alimentação > Supermercado → Restaurantes"]
    assert mudou["Luz"] == ["data: 20/11/2026 → 14/11/2026", "conta: Itaú → Poupança", "pago"]
    assert items(client, q="Mercado")["items"][0]["amount"] == -300

    r = send(client, edited, "atualizar")
    assert (r["lancamentos"], r["alterados"], r["atualizados"]) == (0, 0, 2)
    m = items(client, q="Mercado")["items"][0]
    assert (m["amount"], m["category"]) == (-320, "Restaurantes")
    luz = items(client, q="Luz")["items"][0]
    assert (luz["account_id"], luz["status"], luz["date"]) == (poupanca, "pago", "2026-11-14")
    again = send(client, rebuild(content, rows(export(client))), "atualizar")
    assert (again["atualizados"], again["lancamentos"]) == (0, 0)


def test_estorno_and_codes_from_elsewhere(client, db):
    setup(client, db)
    content = export(client)
    data = rows(content)
    estorno = next(r for r in data if r[1] == "Devolução loja")
    estorno[4] = 60
    data.append([date(2026, 11, 15), "Reembolso loja", "Estorno", None, 30, "Itaú", "Sim", None, None, None, "9999-abcdef"])
    mercado = next(r for r in data if r[1] == "Mercado")
    mercado[10] = mercado[10][:-1] + ("0" if mercado[10][-1] != "0" else "1")  # assinatura que não confere
    r = send(client, rebuild(content, data), "atualizar")
    assert (r["atualizados"], r["lancamentos"]) == (1, 1)  # o código falso vira linha nova; o Mercado igual não repete
    assert items(client, q="Devolução")["items"][0]["amount"] == 60
    assert items(client, q="Reembolso loja")["items"][0]["amount"] == 30
    assert items(client, q="Mercado")["count"] == 1


def test_any_sheet_with_date_and_value_columns(client):
    account(client, "Itaú")
    content = workbook({"Planilha1": [
        ["Data", "Descrição", "Valor", "Tipo", "Categoria"],
        ["05/11/2026", "Padaria do Zé", "-12,50", "", "Alimentação › Padaria e café"],
        [date(2026, 11, 6), "Freela site", 1500, "Receita", "Freelance e extras"],
        [date(2026, 11, 7), "Pet shop", 90, "despesa", "Pets > Ração"],
        [date(2026, 11, 8), "Sem valor", None, "despesa", None],
    ]})
    r = send(client, content)
    assert r["lancamentos"] == 3 and r["categorias_criadas"] == ["Pets > Ração"]
    assert any("Sem valor" in a or "linha 5" in a for a in r["avisos"])
    p = items(client, q="Padaria do Zé")["items"][0]
    assert (p["amount"], p["category"], p["parent"]) == (-12.5, "Padaria e café", "Alimentação")
    assert items(client, q="Freela")["items"][0]["amount"] == 1500
    assert items(client, q="Pet shop")["items"][0]["parent"] == "Pets"
