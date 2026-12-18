"""Testes de interface num navegador de verdade: os fluxos principais, a partir de um banco vazio.

Cada passo usa a tela como uma pessoa usaria e confere o resultado pela API (saldos, faturas, orçamento...).
Os passos dependem uns dos outros e rodam na ordem do arquivo.

Precisam do Playwright: pip install -r requirements-dev.txt && playwright install chromium.
Sem ele, são pulados. Rodar só estes: pytest tests/e2e
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import httpx
import pytest
from openpyxl import load_workbook

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

TODAY = "2026-11-15"
# uma imagem PNG de 1×1 (o conteúdo não importa: a leitura do recibo é simulada)
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415478"
                    "9c63f8ffff3f0005fe02fe0def46b80000000049454e44ae426082")
NOW = "2026-11-15T12:00:00-03:00"
ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    tmp = tempfile.mkdtemp()
    port = free_port()
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp}/e2e.db", "E2E_TODAY": TODAY, "E2E_PORT": str(port)}
    env.pop("FINANCI_PASSWORD", None)
    env.pop("ANTHROPIC_API_KEY", None)
    proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("server.py"))], env=env, cwd=ROOT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            if proc.poll() is not None:
                pytest.fail("o servidor de teste não subiu")
            try:
                if httpx.get(f"{url}/api/status", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        yield url
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as e:  # navegador não instalado
            pytest.skip(f"Chromium do Playwright indisponível: {e}")
        yield b
        b.close()


def new_page(browser, base_url, errors, **opts):
    ctx = browser.new_context(locale="pt-BR", timezone_id="America/Sao_Paulo", base_url=base_url, **opts)
    page = ctx.new_page()
    page.clock.set_fixed_time(NOW)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text}"))
    return ctx, page


@pytest.fixture(scope="module")
def errors():
    return []


@pytest.fixture(scope="module")
def page(browser, base_url, errors):
    ctx, pg = new_page(browser, base_url, errors, viewport={"width": 1280, "height": 860})
    pg.goto("/#/inicio")
    yield pg
    ctx.close()


# ------------------------------------------------------------ ajudas
def api(page, path):
    r = page.request.get(path)
    assert r.ok, r.text()
    return r.json()


def accounts(page):
    return {a["name"]: a for a in api(page, "/api/accounts")}


def sheet(page):
    return page.locator(".sheet").last


def field(scope, label):
    """O campo (input, select ou textarea) cujo rótulo é exatamente `label`."""
    return (scope.locator("label.field").filter(has=scope.page.get_by_text(label, exact=True))
            .locator("input, select, textarea").first)


def done(page, message):
    """Espera o aviso de sucesso e a folha fechar."""
    expect(page.locator(".toast")).to_contain_text(message)
    expect(page.locator(".sheet")).to_have_count(0)


def new_entry(page):
    page.locator(".sidebar").get_by_role("button", name="Novo lançamento").click()
    s = sheet(page)
    expect(s.get_by_role("heading", name="Novo lançamento")).to_be_visible()
    return s


def go(page, route):
    page.goto(f"/#/{route}")
    page.wait_for_load_state("networkidle")


# ------------------------------------------------------------ fluxos
def test_cadastra_conta_pela_tela_de_boas_vindas(page):
    expect(page.get_by_text("Bem-vindo ao Financi")).to_be_visible()
    page.get_by_role("button", name=re.compile("Cadastrar uma conta")).click()
    s = sheet(page)
    field(s, "Nome").fill("Banco")
    field(s, "Saldo inicial").fill("1.000,00")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Conta cadastrada")
    assert accounts(page)["Banco"]["balance"] == 1000


def test_cadastra_carteira_e_cartao(page):
    go(page, "contas")
    page.get_by_role("button", name="Nova conta").click()
    s = sheet(page)
    field(s, "Nome").fill("Carteira")
    field(s, "Tipo").select_option(label="Dinheiro")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Conta cadastrada")

    go(page, "contas/cartoes")
    page.get_by_role("button", name="Novo cartão").click()
    s = sheet(page)
    field(s, "Nome").fill("Cartão")
    field(s, "Limite").fill("5.000,00")
    field(s, "Dia do fechamento").fill("5")
    field(s, "Dia do vencimento").fill("12")
    field(s, "Fatura paga pela conta").select_option(label="Banco")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Cartão cadastrado")
    acc = accounts(page)
    assert acc["Carteira"]["kind"] == "dinheiro"
    assert acc["Cartão"]["kind"] == "cartao"


def test_lanca_despesa(page):
    s = new_entry(page)
    field(s, "Valor").fill("50,00")
    field(s, "Descrição").fill("Mercado")
    field(s, "Categoria").select_option(label="Supermercado")
    field(s, "Conta ou cartão").select_option(label="Banco")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Lançamento salvo")
    assert accounts(page)["Banco"]["balance"] == 950


def test_transfere_entre_contas(page):
    s = new_entry(page)
    s.get_by_role("tab", name="Transferência").click()
    field(s, "Valor").fill("100")
    field(s, "De").select_option(label="Banco")
    field(s, "Para").select_option(label="Carteira")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Lançamento salvo")
    acc = accounts(page)
    assert (acc["Banco"]["balance"], acc["Carteira"]["balance"]) == (850, 100)
    go(page, "lancamentos")
    expect(page.get_by_text("Banco → Carteira")).to_have_count(1)  # os dois lados aparecem como um só


def test_compra_parcelada_no_cartao(page):
    s = new_entry(page)
    field(s, "Valor").fill("600,00")
    field(s, "Descrição").fill("TV")
    field(s, "Conta ou cartão").select_option(label="Cartão")
    s.get_by_role("tab", name="Parcelar").click()
    field(s, "Parcelas").fill("3")
    expect(s.get_by_text("3× de R$ 200,00")).to_be_visible()
    s.get_by_role("button", name="Salvar").click()
    done(page, "3 parcelas lançadas")
    card = accounts(page)["Cartão"]
    invoices = {i["month"]: i for i in api(page, f"/api/cards/{card['id']}/invoices")}
    # comprou dia 15, o cartão fecha dia 5: a primeira parcela cai na fatura de dezembro
    assert [invoices[m]["total"] for m in ("2026-12-01", "2027-01-01", "2027-02-01")] == [200, 200, 200]
    assert accounts(page)["Banco"]["balance"] == 850  # compra no cartão não mexe na conta


def test_paga_fatura(page):
    card = accounts(page)["Cartão"]
    dec = next(i for i in api(page, f"/api/cards/{card['id']}/invoices") if i["month"] == "2026-12-01")
    go(page, f"contas/cartoes/{card['id']}?fatura={dec['id']}")
    page.get_by_role("button", name="Pagar fatura").click()
    s = sheet(page)
    expect(field(s, "Pago com a conta")).to_have_value(str(accounts(page)["Banco"]["id"]))
    s.get_by_role("button", name="Registrar pagamento").click()
    done(page, "Pagamento registrado")
    inv = api(page, f"/api/invoices/{dec['id']}")
    assert (inv["paid"], inv["remaining"], inv["status"]) == (200, 0, "paga")
    assert accounts(page)["Banco"]["balance"] == 650


def test_define_limite_no_orcamento(page):
    go(page, "planejamento/orcamento")
    page.get_by_role("button", name=re.compile("^Alimentação")).click()
    s = sheet(page)
    field(s, "Quanto pode gastar por mês").fill("400")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Limite salvo")
    row = next(r for r in api(page, "/api/budgets?month=2026-11-01")["rows"] if r["name"] == "Alimentação")
    assert (row["limit"], row["spent"], row["remaining"]) == (400, 50, 350)
    expect(page.get_by_text("R$ 350,00 livres")).to_be_visible()


def test_cria_meta_com_plano_e_guarda_dinheiro(page):
    go(page, "planejamento/metas")
    page.get_by_role("button", name="Nova meta").click()
    s = sheet(page)
    field(s, "Nome").fill("Viagem")
    field(s, "Quanto você quer juntar").fill("1.000,00")
    s.locator(".plan-options .chip", has_text="12 meses").click()  # R$ 83,33 por mês
    expect(s.locator(".plan-head")).to_contain_text("R$ 83,33")
    s.get_by_role("button", name="Usar este plano").click()
    done(page, "Meta salva")
    page.get_by_role("button", name="Guardar").click()
    s = sheet(page)
    field(s, "Valor").fill("100")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Aporte registrado")
    goal = next(g for g in api(page, "/api/goals") if g["name"] == "Viagem")
    assert (goal["progress"], goal["missing"]) == (100, 900)
    assert (goal["target_date"], goal["months_left"], goal["monthly_needed"]) == ("2027-11-15", 12, 75)


def test_meta_atingida_comemora(page):
    go(page, "planejamento/metas")
    page.get_by_role("link", name="Detalhes").first.click()
    expect(page.get_by_role("heading", name="Viagem")).to_be_visible()
    expect(page.locator(".milestone.on")).to_have_count(0)
    page.get_by_role("button", name="Guardar").click()
    s = sheet(page)
    field(s, "Valor").fill("900")
    s.get_by_role("button", name="Salvar").click()
    celebration = page.locator(".celebration")
    expect(celebration.get_by_role("heading", name="Meta atingida!")).to_be_visible()
    expect(celebration).to_contain_text("Você juntou R$ 1.000,00 para Viagem")
    page.keyboard.press("Escape")
    expect(page.locator(".milestone.on")).to_have_count(4)
    go(page, "planejamento/metas")  # comemora uma vez só
    expect(page.locator(".celebration")).to_have_count(0)


def test_backup_baixa_e_restaura(page, tmp_path):
    go(page, "ajustes/backup")
    with page.expect_download() as d:
        page.get_by_role("button", name="Baixar backup").click()
    path = tmp_path / "backup.json"
    d.value.save_as(path)
    assert d.value.suggested_filename == f"financi-backup-{TODAY}.json"
    before = {k: len(v["rows"]) for k, v in json.loads(path.read_text())["tables"].items()}
    assert before["fin_transactions"] > 0 and before["fin_goals"] == 1

    # algo muda depois do backup; restaurar volta ao ponto do arquivo
    s = new_entry(page)
    field(s, "Valor").fill("1,00")
    field(s, "Descrição").fill("Depois do backup")
    field(s, "Conta ou cartão").select_option(label="Banco")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Lançamento salvo")
    go(page, "ajustes/backup")
    page.locator("input[type=file]").set_input_files(str(path))
    expect(page.locator(".restore-preview")).to_contain_text(f"Backup de {TODAY[8:]}/{TODAY[5:7]}/{TODAY[:4]}")
    button = page.get_by_role("button", name="Restaurar este backup")
    expect(button).to_be_disabled()
    page.get_by_label("Digite RESTAURAR").fill("restaurar")
    button.click()
    expect(page.locator(".toast")).to_contain_text("Backup restaurado")
    assert not api(page, "/api/transactions?q=Depois%20do%20backup")["items"]
    assert len(api(page, "/api/transactions?limit=2000")["items"]) == before["fin_transactions"]


def test_planilha_exporta_e_importa_de_volta(page, tmp_path):
    go(page, "lancamentos?period=tudo")
    page.get_by_role("button", name="Exportar").click()
    with page.expect_download() as d:
        sheet(page).get_by_text("Planilha do Excel (.xlsx)").click()
    path = tmp_path / "lancamentos.xlsx"
    d.value.save_as(path)
    assert d.value.suggested_filename == f"lancamentos-{TODAY}.xlsx"

    # no "Excel": muda o valor de uma linha e acrescenta outra no fim
    wb = load_workbook(path)
    ws = wb["Lançamentos"]
    assert [c.value for c in ws[1]][:5] == ["Data", "Descrição", "Tipo", "Categoria", "Valor (R$)"]
    row = ws[3]
    edited_id, new_value = int(row[10].value.split("-")[0]), row[4].value + 10
    row[4].value = new_value
    ws.append([date.fromisoformat(TODAY), "Feira da planilha", "Despesa", "Supermercado", 55.5, "Banco", "Sim"])
    wb.save(path)

    page.get_by_role("button", name="Importar").click()
    s = sheet(page)
    s.locator("input[type=file]").set_input_files(str(path))
    expect(s.get_by_text("Feira da planilha")).to_be_visible()
    expect(s.get_by_text(re.compile(r"^valor: "))).to_be_visible()
    s.get_by_text(re.compile("Atualizar no app")).click()
    s.get_by_role("button", name="Adicionar 1 e atualizar 1").click()
    expect(s.locator(".alert")).to_contain_text("Entrou 1 lançamento. 1 lançamento atualizado.")
    assert api(page, "/api/transactions?q=Feira%20da%20planilha")["items"][0]["amount"] == -55.5
    assert abs(api(page, f"/api/transactions/{edited_id}")["amount"]) == new_value

    s.get_by_role("button", name="Desfazer").click()  # tira só o que entrou
    expect(page.locator(".toast")).to_contain_text("Importação desfeita")
    assert not api(page, "/api/transactions?q=Feira%20da%20planilha")["items"]
    page.keyboard.press("Escape")


def test_recorrencia_alterada_dali_em_diante(page):
    s = new_entry(page)
    field(s, "Valor").fill("1.500,00")
    field(s, "Descrição").fill("Aluguel")
    field(s, "Conta ou cartão").select_option(label="Banco")
    field(s, "Data").fill("2026-11-20")
    s.get_by_role("tab", name="Repetir").click()
    s.get_by_role("button", name="Salvar").click()
    done(page, "Recorrência criada")

    go(page, "lancamentos?month=2027-01")
    page.locator(".item", has_text="Aluguel").click()
    s = sheet(page)
    field(s, "Valor").fill("1.600,00")
    s.get_by_role("button", name="Salvar").click()
    sheet(page).get_by_role("button", name=re.compile("^Este e os próximos")).click()
    done(page, "Alteração salva")

    sid = next(x["id"] for x in api(page, "/api/series") if x["description"] == "Aluguel")
    items = api(page, f"/api/transactions?series_id={sid}&start=2026-11-01&end=2027-04-30")["items"]
    by_date = {t["date"]: -t["amount"] for t in items}
    assert by_date["2026-11-20"] == by_date["2026-12-20"] == 1500
    assert by_date["2027-01-20"] == by_date["2027-02-20"] == by_date["2027-04-20"] == 1600


def aluguel(page):
    sid = next(x["id"] for x in api(page, "/api/series") if x["description"] == "Aluguel")
    items = api(page, f"/api/transactions?series_id={sid}&start=2026-11-01&end=2027-12-31")["items"]
    return {t["date"][:7]: -t["amount"] for t in items}


def test_mes_a_mes_muda_um_mes_ou_dali_em_diante(page):
    go(page, "planejamento")
    row = page.locator("tr", has=page.locator("td.lbl", has_text="Aluguel"))
    expect(row.locator('td[data-month="2027-02"]')).to_have_text("1.600,00")

    # só em fevereiro
    row.locator('td[data-month="2027-02"]').click()
    pop = page.locator(".cell-pop")
    pop.locator("input").fill("1.450,00")
    pop.get_by_role("button", name="Só em fevereiro").click()
    expect(page.locator(".toast")).to_contain_text("só em fevereiro")
    expect(row.locator('td[data-month="2027-02"]')).to_have_text("1.450,00")
    got = aluguel(page)
    assert (got["2027-01"], got["2027-02"], got["2027-03"]) == (1600, 1450, 1600)

    # de março em diante (Enter não: escolhe o botão)
    row.locator('td[data-month="2027-03"]').click()
    pop.locator("input").fill("1.700")
    pop.get_by_role("button", name="De março em diante").click()
    expect(page.locator(".toast")).to_contain_text("de março em diante")
    expect(row.locator('td[data-month="2027-06"]')).to_have_text("1.700,00")
    got = aluguel(page)
    assert (got["2027-02"], got["2027-03"], got["2027-06"]) == (1450, 1700, 1700)
    assert next(x for x in api(page, "/api/series") if x["description"] == "Aluguel")["amount"] == 1700

    # excluir só abril
    row.locator('td[data-month="2027-04"]').click()
    pop.get_by_role("button", name="Excluir de abril").click()
    expect(page.locator(".toast")).to_contain_text("excluído de abril")
    expect(row.locator('td[data-month="2027-04"]')).to_have_text("")
    assert "2027-04" not in aluguel(page) and aluguel(page)["2027-05"] == 1700

    # encerrar a partir de julho
    row.locator('td[data-month="2027-07"]').click()
    pop.get_by_role("button", name="Encerrar daqui em diante").click()
    sheet(page).get_by_role("button", name="Encerrar").click()
    expect(page.locator(".toast")).to_contain_text("encerrado a partir de julho")
    got = aluguel(page)
    assert "2027-06" in got and not any(m >= "2027-07" for m in got)


def grid_place(page, label):
    """(seção, grupo) da linha no Mês a mês, pela API."""
    g = api(page, "/api/planning/grid?months=6")
    return next((s["key"], r["group_id"]) for s in g["sections"] for r in s["rows"] if r["label"] == label)


def test_mes_a_mes_move_linhas_e_cria_grupos(page):
    go(page, "planejamento")
    grid = page.locator(".sheet-grid")
    # a TV parcelada no cartão vai para um subgrupo novo dentro de Contas fixas, pelo nome da linha
    grid.locator("td.lbl button", has_text="TV").click()
    s = sheet(page)
    expect(s.get_by_role("heading", name="TV")).to_be_visible()
    s.get_by_role("button", name=re.compile("Novo grupo")).click()
    s = sheet(page)
    field(s, "Nome").fill("Cartão C6")
    field(s, "Onde fica").select_option("fixas")
    expect(s.locator("label.check", has_text="TV").locator("input")).to_be_checked()
    s.locator("label.check", has_text="Aluguel").locator("input").check()
    s.get_by_role("button", name="Criar grupo").click()
    done(page, "criado com 2 linhas")
    sub = grid.locator("tr.sub", has_text="Cartão C6")
    expect(sub).to_be_visible()
    expect(grid.locator("tr.in-sub", has_text="TV")).to_be_visible()
    gid = next(g["id"] for g in api(page, "/api/planning/grid")["groups"] if g["name"] == "Cartão C6")
    assert grid_place(page, "TV") == grid_place(page, "Aluguel") == ("fixas", gid)

    # mover a linha de volta: escolhe a seção na lista
    grid.locator("td.lbl button", has_text="TV").click()
    sheet(page).get_by_role("button", name=re.compile("^Parcelas e empréstimos")).click()
    done(page, "TV agora em Parcelas e empréstimos")
    assert grid_place(page, "TV") == ("parcelas", None)

    # o subgrupo vira uma seção própria e depois é excluído: o Aluguel volta para Contas fixas
    sub.locator("button.grp").click()
    s = sheet(page)
    expect(s.get_by_role("heading", name="Editar grupo")).to_be_visible()
    field(s, "Onde fica").select_option("own:saida")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Grupo “Cartão C6” salvo")
    own = grid.locator("tr.sec.custom", has_text="Cartão C6")
    expect(own).to_be_visible()
    assert grid_place(page, "Aluguel") == (f"g{gid}", gid)
    own.locator("button.grp").click()
    sheet(page).get_by_role("button", name="Excluir grupo").click()
    sheet(page).get_by_role("button", name="Excluir grupo").click()  # a confirmação
    done(page, "Grupo “Cartão C6” excluído")
    assert grid_place(page, "Aluguel") == ("fixas", None) and api(page, "/api/planning/grid")["groups"] == []


def test_exclui_lancamento(page):
    go(page, "lancamentos")
    page.locator(".item", has_text="Mercado").click()
    sheet(page).get_by_role("button", name="Excluir").click()
    expect(sheet(page).get_by_role("heading", name="Excluir lançamento")).to_be_visible()
    sheet(page).get_by_role("button", name="Excluir").click()
    done(page, "Lançamento excluído")
    assert accounts(page)["Banco"]["balance"] == 700  # 1000 - 100 (transferência) - 200 (fatura)


def test_importa_fatura_em_csv(page):
    go(page, "ajustes/importar")
    csv = b"date,title,amount\n2026-11-08,Livraria Cultura,45.00\n2026-11-12,Cafeteria,12.50\n"
    page.locator("input[type=file][multiple]").set_input_files(files=[{"name": "fatura.csv", "mimeType": "text/csv", "buffer": csv}])
    preview = page.locator(".card", has_text="fatura.csv")
    field(preview, "Conta do extrato").select_option(label="Cartão")
    expect(preview.get_by_text(re.compile("^Sugerido"))).to_be_visible()  # fatura com compras positivas: inverter
    preview.get_by_role("button", name="Importar 2 lançamentos").click()
    expect(page.get_by_text("2 lançamentos novos")).to_be_visible()
    card = accounts(page)["Cartão"]
    got = {t["description"]: t for t in api(page, f"/api/transactions?account_id={card['id']}&period=tudo")["items"]}
    assert got["Livraria Cultura"]["amount"] == -45 and got["Cafeteria"]["invoice_month"] == "2026-12-01"
    assert accounts(page)["Banco"]["balance"] == 700  # compra no cartão não mexe na conta
    assert api(page, "/api/imports")[0]["kind"] == "csv"


def test_exclui_varios_de_uma_vez(page):
    go(page, "lancamentos")
    page.get_by_role("button", name="Selecionar").click()
    for name in ("Livraria Cultura", "Cafeteria"):
        page.locator(".item", has_text=name).locator("input.cb").check()
    page.locator(".selbar").get_by_role("button", name="Excluir").click()
    sheet(page).get_by_role("button", name="Excluir").click()
    expect(page.locator(".toast")).to_contain_text("2 lançamentos excluídos")
    card = accounts(page)["Cartão"]
    names = {t["description"] for t in api(page, f"/api/transactions?account_id={card['id']}")["items"]}
    assert not names & {"Livraria Cultura", "Cafeteria"}


def test_aviso_de_orcamento_a_75_por_cento(page):
    banco = accounts(page)["Banco"]["id"]
    sup = next(k["id"] for c in api(page, "/api/categories") for k in c["children"] if k["name"] == "Supermercado")
    r = page.request.post("/api/transactions", data={"kind": "despesa", "amount": 300, "description": "Atacado", "account_id": banco,
                                                      "category_id": sup, "date": TODAY, "paid": True})
    assert r.ok, r.text()
    go(page, "inicio")
    alert = page.locator(".budget-alert", has_text="Alimentação")
    expect(alert).to_contain_text("75% do limite usado")  # 300 de 400
    alert.get_by_role("button", name="Dispensar").click()
    expect(alert).to_have_count(0)
    go(page, "planejamento/orcamento")
    expect(page.locator(".budget-alert", has_text="Alimentação")).to_be_visible()  # no orçamento continua


def test_entende_frases_faladas(page):
    got = page.evaluate("""async () => {
      const { parseSpoken } = await import("/static/lib/spoken.js");
      return ["gastei 45 reais e 90 centavos no mercado ontem", "recebi 3 mil de salário dia 5",
              "comprei um tênis de trezentos reais em três vezes", "padaria doze e cinquenta",
              "pix de R$ 1.250,00 para o encanador"].map((s) => parseSpoken(s, "2026-11-15"));
    }""")
    assert got[0] == {"date": "2026-11-14", "amount": 45.9, "kind": "despesa", "description": "Mercado"}
    assert got[1] == {"date": "2026-11-05", "amount": 3000, "kind": "receita", "description": "Salário"}
    assert got[2] == {"installments": 3, "amount": 300, "kind": "despesa", "description": "Tênis"}
    assert got[3] == {"amount": 12.5, "kind": "despesa", "description": "Padaria"}
    assert got[4] == {"amount": 1250, "kind": "despesa", "description": "Pix para o encanador"}


FAKE_MIC = """() => { window.SpeechRecognition = window.webkitSpeechRecognition = class {
  start() { setTimeout(() => { this.onresult?.({ results: [[{ transcript: "almoço 32 reais e 50 centavos ontem" }]] }); this.onend?.(); }, 50); }
  stop() { this.onend?.(); } }; }"""


def test_lanca_falando(browser, base_url, errors):
    """O microfone é simulado: o navegador "ouve" a frase e o formulário se preenche; a pessoa confere e salva."""
    ctx, pg = new_page(browser, base_url, errors, viewport={"width": 1280, "height": 860})
    try:
        ctx.add_init_script(script=f"({FAKE_MIC})()")
        pg.goto("/#/inicio")
        s = new_entry(pg)
        s.get_by_role("button", name="Falar").click()
        expect(s.locator(".capture-note")).to_contain_text("Ouvi “almoço 32 reais e 50 centavos ontem”")
        expect(field(s, "Valor")).to_have_value("32,50")
        expect(field(s, "Descrição")).to_have_value("Almoço")
        field(s, "Conta ou cartão").select_option(label="Banco")
        s.get_by_role("button", name="Salvar").click()
        done(pg, "Lançamento salvo")
        t = next(t for t in api(pg, "/api/transactions?q=Almo%C3%A7o")["items"])
        assert t["amount"] == -32.5 and t["date"] == "2026-11-14"
    finally:
        ctx.close()
    assert errors == []


def ai_on(pg):
    """Liga a IA só na tela (o servidor de teste não tem chave): status, recibo e assistente respondem simulados."""
    def status(route):
        r = route.fetch()
        route.fulfill(response=r, json={**r.json(), "ai": True})
    pg.route("**/api/status", status)
    pg.route("**/api/receipt", lambda route: route.fulfill(json={
        "kind": "despesa", "amount": 187.9, "date": "2026-11-14", "description": "Mercado Bom Preço", "category_id": None}))
    pg.route("**/api/assistant", lambda route: route.fulfill(json={
        "reply": "Você gastou **R$ 50,00** em Supermercado.\n- Mercado: R$ 50,00\n\nDefina um limite no Orçamento."}))


def test_lanca_pela_foto_do_recibo(browser, base_url, errors):
    ctx, pg = new_page(browser, base_url, errors, viewport={"width": 1280, "height": 860})
    try:
        ai_on(pg)
        pg.goto("/#/inicio")
        s = new_entry(pg)
        s.locator("input[type=file]").set_input_files(files=[{"name": "recibo.png", "mimeType": "image/png", "buffer": PNG}])
        expect(s.locator(".capture-note")).to_contain_text("Campos preenchidos pela foto")
        expect(field(s, "Valor")).to_have_value("187,90")
        expect(field(s, "Descrição")).to_have_value("Mercado Bom Preço")
        expect(field(s, "Data")).to_have_value("2026-11-14")
    finally:
        ctx.close()
    assert errors == []


def test_assistente_responde(browser, base_url, errors):
    ctx, pg = new_page(browser, base_url, errors, viewport={"width": 1280, "height": 860})
    try:
        ai_on(pg)
        pg.goto("/#/aprender")
        pg.get_by_role("button", name=re.compile("Pergunte sobre o seu dinheiro")).click()
        s = sheet(pg)
        s.get_by_role("button", name="Para onde foi meu dinheiro este mês?").click()
        expect(s.locator(".bubble.user")).to_have_text("Para onde foi meu dinheiro este mês?")
        answer = s.locator(".bubble.assistant").last
        expect(answer.locator("b")).to_have_text("R$ 50,00")
        expect(answer.locator("li")).to_have_text("Mercado: R$ 50,00")
        s.get_by_role("button", name="Nova conversa").click()
        expect(s.locator(".bubble")).to_have_count(0)
    finally:
        ctx.close()
    assert errors == []


def test_le_uma_licao(page):
    go(page, "aprender")
    page.get_by_role("link", name="A regra 50/30/20").click()
    expect(page.get_by_role("heading", name="A regra 50/30/20")).to_be_visible()
    page.get_by_role("button", name=re.compile("Concluir")).click()
    expect(page).to_have_url(re.compile("#/aprender/montar-orcamento"))
    go(page, "aprender")
    expect(page.locator(".lesson-row.read")).to_have_count(1)


def brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def test_consignado_taxa_pelo_valor_recebido_e_quitacao_numa_data(page):
    page.locator(".sidebar").get_by_role("link", name="Consignados").click()
    expect(page.get_by_text("Nenhum consignado cadastrado")).to_be_visible()
    page.get_by_role("button", name="Novo consignado").click()
    s = sheet(page)
    field(s, "Nome").fill("Consignado banco")
    field(s, "Parcela").fill("500,00")
    field(s, "Valor recebido").fill("5.000,00")  # sem a taxa: o app calcula o custo efetivo
    field(s, "Recebido em").fill("2026-11-05")
    field(s, "Vencimento da 1ª parcela").fill("2026-12-05")
    field(s, "Total de parcelas").fill("12")
    field(s, "Parcelas saem da conta").select_option(label="Banco")
    s.get_by_role("button", name="Salvar").click()
    done(page, "Contrato cadastrado")
    first = api(page, "/api/loans")["loans"][0]
    assert first["rate_source"] == "valor recebido" and 2.8 < first["rate"] < 3.0 and first["remaining"] == 12
    expect(page.locator("table.t.click")).to_contain_text("pelo valor recebido")

    r = page.request.post("/api/loans", data={"name": "Consignado 2", "loan_kind": "consignado", "installment": 300, "monthly_rate": 2,
                                              "first_due": "2026-12-10", "total": 6, "account_id": accounts(page)["Banco"]["id"]})
    assert r.ok, r.text()
    page.reload()
    page.wait_for_load_state("networkidle")
    planner = page.locator(".card", has=page.get_by_role("heading", name="Simular quitação"))
    planner.locator("input[type=date]").fill("2027-02-01")
    planner.locator("label.check", has_text="Consignado 2").locator("input").uncheck()
    sim = api(page, f"/api/loans/simulate?on=2027-02-01&ids={first['id']}")
    assert sim["relief"] == 500 and sim["loans"][0]["before"] == 2  # dez e jan ainda saem; a partir de fev, alivia
    expect(planner).to_contain_text(brl(sim["value"]))
    expect(planner).to_contain_text("+R$ 500,00/mês a partir de fev/27")
    planner.get_by_role("button", name="Registrar quitação").click()
    sheet(page).get_by_role("button", name="Registrar", exact=True).click()
    done(page, "Quitação registrada")
    loans = {x["name"]: x for x in api(page, "/api/loans")["loans"]}
    assert loans["Consignado banco"]["payoff"]["date"] == "2027-02-01" and loans["Consignado banco"]["remaining"] == 2
    assert loans["Consignado 2"]["payoff"] is None
    go(page, "inicio")
    expect(page.locator(".item", has_text="Consignados")).to_contain_text("2 contratos")


ROUTES = ["inicio", "lancamentos", "lancamentos?status=atrasado", "contas", "contas/cartoes", "contas/emprestimos", "consignados",
          "planejamento", "planejamento/orcamento", "planejamento/compromissos", "planejamento/metas", "relatorios",
          "relatorios?view=categorias", "relatorios?view=saldo", "relatorios?view=projecao",
          "relatorios?view=geral&per=semana", "relatorios?view=geral&per=ano", "aprender", "aprender/reserva-de-emergencia",
          "planejamento/metas/1", "ajustes", "ajustes/perfil", "ajustes/backup", "ajustes/importar", "ajustes/categorias",
          "ajustes/regras", "ajustes/pessoas",
          "ajustes/apagar"]


def test_todas_as_telas_abrem_sem_erro(page, errors):
    for route in ROUTES:
        go(page, route)
        text = page.locator("main").inner_text()
        assert not re.search(r"undefined|NaN|\[object", text), f"{route}: {text[:200]}"
    assert errors == []


def test_celular_navega_e_abre_o_formulario(browser, base_url, errors):
    ctx, pg = new_page(browser, base_url, errors, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    try:
        pg.goto("/#/inicio")
        expect(pg.locator(".sidebar")).to_be_hidden()
        pg.locator(".tabbar").get_by_role("link", name="Relatórios").click()
        expect(pg.get_by_role("heading", name="Relatórios", level=1)).to_be_visible()
        pg.locator(".tabbar").get_by_role("link", name="Planejar").click()
        expect(pg.locator(".sheet-grid")).to_be_visible()  # o Mês a mês abre primeiro
        pg.locator(".tabbar").get_by_role("button", name="Novo lançamento").click()  # o + no meio da barra
        expect(sheet(pg).get_by_role("heading", name="Novo lançamento")).to_be_visible()
        pg.keyboard.press("Escape")
        expect(pg.locator(".sheet")).to_have_count(0)
    finally:
        ctx.close()
    assert errors == []


def test_apaga_todos_os_dados(page):
    """Por último: apaga a base inteira (só com a palavra de confirmação) e volta ao começo."""
    go(page, "ajustes")
    page.get_by_role("link", name=re.compile("Apagar todos os dados")).click()
    expect(page.get_by_role("heading", name="Isto apaga tudo")).to_be_visible()
    button = page.get_by_role("button", name="Apagar todos os dados")
    expect(button).to_be_disabled()
    page.get_by_label("Digite APAGAR").fill("apagar")
    button.click()
    expect(page.locator(".toast")).to_contain_text("Todos os dados foram apagados")
    expect(page.get_by_text("Bem-vindo ao Financi")).to_be_visible()
    assert api(page, "/api/accounts") == [] and api(page, "/api/transactions")["items"] == []
    assert api(page, "/api/categories")  # as categorias padrão voltam
