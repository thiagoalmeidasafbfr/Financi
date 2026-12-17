"""Planilha: modelo, importação (adicionar/substituir) e abas do modelo antigo."""
import io
from datetime import date

from openpyxl import Workbook, load_workbook

from tests.conftest import account, cat, items, ok


def workbook(sheets: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def send(client, content: bytes, mode="adicionar", status=200):
    r = client.post("/api/imports/sheet", files={"file": ("p.xlsx", content)}, data={"mode": mode})
    assert r.status_code == status, r.text
    return r.json()


def test_template_has_lists(client):
    account(client, "Itaú")
    r = client.get("/api/imports/template")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Leia-me", "Listas", "Recorrentes", "Lançamentos", "Empréstimos", "Orçamento"]
    assert wb["Listas"]["B1"].value == "Itaú" and wb["Recorrentes"]["A1"].value == "Descrição"


def test_import_all_sections(client):
    a = account(client, "Itaú", opening_balance=100)
    content = workbook({
        "Recorrentes": [["Descrição", "Tipo", "Categoria", "Valor (R$)", "Frequência", "Início", "Fim", "Conta"],
                        ["ajuda", "ajuda", "ajuda", "ajuda", "ajuda", "ajuda", "ajuda", "ajuda"],
                        ["Aluguel", "Despesa", "Aluguel", "2.000,00", "Todo mês", "10/12/2026", "", "Itaú"],
                        ["Salário", "Receita", "Salário", 8000, "Todo mês", date(2026, 12, 5), "", ""],
                        ["Sem valor", "Despesa", "", "", "Todo mês", "01/12/2026", "", ""]],
        "Lançamentos": [["Data", "Descrição", "Tipo", "Categoria", "Valor (R$)", "Conta", "Pago", "Vencimento", "Parcelas"],
                        ["01/11/2026", "Mercado", "Despesa", "Supermercado", 300, "Itaú", "Sim", "", ""],
                        ["20/11/2026", "Óculos", "Despesa", "Óticas", 900, "Conta inexistente", "Não", "", 3]],
        "Empréstimos": [["Nome", "Tipo", "Credor", "Parcela (R$)", "Juros a.m. (%)", "1ª parcela", "Nº de parcelas", "Última parcela",
                         "Parcelas pagas", "Saldo devedor (sem prazo)", "Conta"],
                        ["Consignado", "Consignado", "PAN", 450, "1,89", "05/12/2026", 24, "", "", "", ""]],
        "Orçamento": [["Categoria", "Limite (R$)", "Mês"], ["Alimentação", 1500, ""]],
    })
    r = send(client, content)
    assert (r["recorrentes"], r["lancamentos"], r["emprestimos"], r["orcamento"]) == (2, 2, 1, 1)
    assert r["categorias_criadas"] == ["Óticas"]
    assert any("Sem valor" in w or "linha 5" in w for w in r["avisos"])
    assert any("Conta inexistente" in w for w in r["avisos"])
    assert items(client, q="Aluguel")["count"] == 12 and items(client, q="Óculos")["count"] == 3
    assert next(x for x in client.get("/api/accounts").json() if x["id"] == a)["balance"] == -200
    assert ok(client.get("/api/loans"))["loans"][0]["remaining"] == 24
    assert ok(client.get("/api/budgets"))["totals"]["limit"] == 1500
    # de novo, adicionar: nada duplica
    again = send(client, content)
    assert again["ignorados"] == 5 and items(client, q="Aluguel")["count"] == 12 and items(client, q="Óculos")["count"] == 3
    # substituir: as recorrências pendentes da planilha anterior saem e voltam as novas
    changed = workbook({"Recorrentes": [["Descrição", "Tipo", "Categoria", "Valor (R$)", "Frequência", "Início"],
                                        ["Aluguel", "Despesa", "Aluguel", 2100, "Todo mês", "10/12/2026"]]})
    r = send(client, changed, "substituir")
    assert r["removidos"] == 24 and items(client, q="Aluguel")["items"][0]["amount"] == -2100
    assert items(client, q="Salário")["count"] == 0 and items(client, q="Mercado")["count"] == 1
    assert cat(client, "Óticas")


def test_legacy_sheets_are_read(client):
    account(client, "Itaú")
    content = workbook({
        "Previstos": [["Nome", "Tipo", "Categoria", "Valor (R$)", "Frequência", "Início", "Fim", "Dia do vencimento"],
                      ["Escola", "Despesa", "Escola", 1200, "Todo mês", "2026-12", "2027-02", 15],
                      ["IPVA", "Despesa", "Impostos", 1500, "Uma vez", "2027-01", "", 20]],
        "Atrasos": [["Nome", "Categoria", "Valor (R$)", "Mês do vencimento", "Dia do vencimento"],
                    ["Luz", "Energia", 180, "2026-10", 12]],
        "Dívidas": [["Nome", "Tipo", "Parcela (R$)", "Juros a.m. (%)", "1ª parcela", "Nº de parcelas"],
                    ["Financiamento", "Financiamento", 900, 0.012, "2026-01-10", 36]],
    })
    r = send(client, content)
    assert r["recorrentes"] == 1 and r["lancamentos"] == 2 and r["emprestimos"] == 1, r
    assert [t["date"] for t in sorted(items(client, q="Escola")["items"], key=lambda t: t["date"])] == [
        "2026-12-15", "2027-01-15", "2027-02-15"]
    assert items(client, q="Luz")["items"][0]["status"] == "atrasado"
    assert ok(client.get("/api/loans"))["loans"][0]["monthly_rate"] == 1.2


def test_bad_file(client):
    assert "xlsx" in send(client, b"isto nao e excel", status=400)["detail"]
    assert "abas" in send(client, workbook({"Outra": [["a"]]}), status=400)["detail"]
