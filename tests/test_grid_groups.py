"""Mês a mês: mover linhas de seção, criar grupos próprios e subgrupos dentro de uma seção."""
from tests.conftest import account, card, ok, tx


def grid(client, **params):
    return ok(client.get("/api/planning/grid", params={"months": 6, **params}))


def section(g, key):
    return next(s for s in g["sections"] if s["key"] == key)


def where(g, label):
    """(seção, grupo) em que a linha aparece."""
    for s in g["sections"]:
        for r in s["rows"]:
            if r["label"] == label:
                return s["key"], r["group_id"]
    raise AssertionError(label)


def key(g, label):
    return next(r["key"] for s in g["sections"] for r in s["rows"] if r["label"] == label)


def setup(client):
    a = account(client, opening_balance=5000)
    c = card(client, "C6", closing_day=5, due_day=12)
    tx(client, account_id=c, amount=250, description="C6", date="2026-11-20", repeat={"frequency": "mensal"})
    tx(client, account_id=a, amount=120, description="Luz", date="2026-11-20", repeat={"frequency": "mensal"})
    tx(client, account_id=c, amount=900, description="Sofá", date="2026-11-20", installments=3)
    tx(client, account_id=a, kind="receita", amount=8000, description="Salário", date="2026-12-05", repeat={"frequency": "mensal"})
    tx(client, account_id=a, amount=700, description="IPVA", date="2027-01-20", paid=False)
    return grid(client)


def test_move_row_to_another_section_and_back(client):
    """A recorrência do C6 é uma parcela do cartão: sai de Contas fixas e vai para Parcelas e empréstimos."""
    g = setup(client)
    before = g["totals"]
    assert where(g, "C6") == ("fixas", None)
    c6 = key(g, "C6")
    ok(client.put("/api/planning/grid/place", json={"key": c6, "section": "parcelas"}))
    g = grid(client)
    assert where(g, "C6") == ("parcelas", None)
    r = next(r for r in section(g, "parcelas")["rows"] if r["label"] == "C6")
    assert r["home"] == "fixas" and r["series_kind"] == "recorrente"
    assert section(g, "fixas")["totals"][1] == 120 and section(g, "parcelas")["totals"][1] == 250 + 300
    assert g["totals"] == before  # mudar de lugar não muda os totais

    # voltar para a própria seção = lugar automático
    ok(client.put("/api/planning/grid/place", json={"key": c6, "section": "fixas"}))
    assert where(grid(client), "C6") == ("fixas", None)
    ok(client.put("/api/planning/grid/place", json={"key": c6, "section": "agendadas"}))
    ok(client.put("/api/planning/grid/place", json={"key": c6}))
    assert where(grid(client), "C6") == ("fixas", None)


def test_subgroup_inside_a_section(client):
    g = setup(client)
    made = ok(client.post("/api/planning/grid/groups", json={"name": "  Cartão   C6 ", "section": "parcelas",
                                                              "keys": [key(g, "C6"), key(g, "Sofá")]}), 201)
    assert made["name"] == "Cartão C6" and made["section"] == "parcelas" and made["flow"] == "saida"
    g = grid(client)
    assert where(g, "C6") == ("parcelas", made["id"]) and where(g, "Sofá") == ("parcelas", made["id"])
    sub = section(g, "parcelas")["groups"]
    assert sub == [{"id": made["id"], "name": "Cartão C6", "totals": sub[0]["totals"], "late": 0}]
    assert sub[0]["totals"][:4] == [550, 550, 550, 250]
    assert section(g, "parcelas")["totals"][:4] == [550, 550, 550, 250]
    assert g["groups"] == [{"id": made["id"], "name": "Cartão C6", "section": "parcelas", "flow": "saida"}]

    # mesmo nome no mesmo lugar não pode; em outra seção pode
    r = client.post("/api/planning/grid/groups", json={"name": "cartão c6", "section": "parcelas"})
    assert r.status_code == 409 and "Cartão C6" in r.json()["detail"]
    ok(client.post("/api/planning/grid/groups", json={"name": "Cartão C6", "section": "fixas"}), 201)

    # trocar as linhas do grupo: o Sofá volta para o lugar automático (Parcelas, solto)
    ok(client.put(f"/api/planning/grid/groups/{made['id']}", json={"keys": [key(g, "C6")]}))
    g = grid(client)
    assert where(g, "Sofá") == ("parcelas", None) and where(g, "C6") == ("parcelas", made["id"])

    # o subgrupo vira uma seção própria da tabela, com as linhas dentro
    ok(client.put(f"/api/planning/grid/groups/{made['id']}", json={"name": "Cartões", "section": None}))
    g = grid(client)
    own = section(g, f"g{made['id']}")
    assert own["title"] == "Cartões" and own["custom"] and own["flow"] == "saida" and own["groups"] == []
    assert [r["label"] for r in own["rows"]] == ["C6"]
    keys = [s["key"] for s in g["sections"]]
    assert keys.index(f"g{made['id']}") == keys.index("dia_a_dia") - 1  # antes do dia a dia
    assert g["totals"]["saidas"][1] == 250 + 120 + 300 + (g["budget"][1] if g["budget"] else 0)

    # apagar o grupo: a linha volta para Contas fixas
    assert ok(client.delete(f"/api/planning/grid/groups/{made['id']}"))["returned"] == 1
    g = grid(client)
    assert where(g, "C6") == ("fixas", None) and f"g{made['id']}" not in [s["key"] for s in g["sections"]]


def test_own_sections_for_income_and_expense(client):
    g = setup(client)
    renda = ok(client.post("/api/planning/grid/groups", json={"name": "Renda fixa", "flow": "entrada",
                                                               "keys": [key(g, "Salário")]}), 201)
    casa = ok(client.post("/api/planning/grid/groups", json={"name": "Casa", "keys": [key(g, "Luz"), key(g, "IPVA")]}), 201)
    assert casa["flow"] == "saida" and casa["section"] is None
    g = grid(client)
    keys = [s["key"] for s in g["sections"]]
    assert keys[:2] == ["entradas", f"g{renda['id']}"]
    assert section(g, f"g{renda['id']}")["flow"] == "entrada"
    assert where(g, "Salário") == (f"g{renda['id']}", renda["id"]) and where(g, "IPVA") == (f"g{casa['id']}", casa["id"])
    t = g["totals"]
    assert t["entradas"][1] == 8000 and t["saidas"][2] == 250 + 120 + 300 + 700

    # entrada não vai para grupo de saídas, nem para uma seção de saídas
    for body in ({"key": key(g, "Salário"), "group_id": casa["id"]}, {"key": key(g, "Salário"), "section": "fixas"}):
        r = client.put("/api/planning/grid/place", json=body)
        assert r.status_code == 400 and "Entradas" in r.json()["detail"]
    r = client.post("/api/planning/grid/groups", json={"name": "Misturado", "keys": [key(g, "Luz"), key(g, "Salário")]})
    assert r.status_code == 400
    assert "Misturado" not in [x["name"] for x in grid(client)["groups"]]  # nada foi criado
    r = client.put(f"/api/planning/grid/groups/{casa['id']}", json={"section": "entradas"})
    assert r.status_code == 400

    # grupo vazio continua na tabela (para receber linhas), e sem nome não dá
    vazio = ok(client.post("/api/planning/grid/groups", json={"name": "Viagens"}), 201)
    assert section(grid(client), f"g{vazio['id']}")["rows"] == []
    assert client.post("/api/planning/grid/groups", json={"name": "   "}).status_code == 400
    assert client.put("/api/planning/grid/place", json={"key": "x9"}).status_code == 400
    assert client.put("/api/planning/grid/place", json={"key": "s99999", "section": "fixas"}).status_code == 404
    assert client.delete("/api/planning/grid/groups/99999").status_code == 404


def test_category_and_scheduled_rows_move_too(client):
    a = account(client, opening_balance=1000)
    tx(client, account_id=a, amount=80, description="Mercado do mês", date="2026-11-03")
    tx(client, account_id=a, amount=700, description="IPTU", date="2027-02-10", paid=False)
    g = grid(client)
    gasto = next(r for r in section(g, "dia_a_dia")["rows"])
    sub = ok(client.post("/api/planning/grid/groups", json={"name": "Casa", "section": "fixas",
                                                             "keys": [gasto["key"], key(g, "IPTU")]}), 201)
    g = grid(client)
    assert where(g, gasto["label"]) == ("fixas", sub["id"]) and where(g, "IPTU") == ("fixas", sub["id"])
    assert section(g, "dia_a_dia")["rows"] == []
    # um IPTU novo com o mesmo nome cai na mesma linha, no mesmo grupo
    tx(client, account_id=a, amount=700, description="IPTU", date="2027-03-10", paid=False)
    r = next(r for r in section(grid(client), "fixas")["rows"] if r["label"] == "IPTU")
    assert r["group_id"] == sub["id"] and r["cells"][4]["v"] == 700


def test_groups_go_with_backup_and_reset(client):
    g = setup(client)
    made = ok(client.post("/api/planning/grid/groups", json={"name": "Cartão C6", "section": "parcelas",
                                                              "keys": [key(g, "C6")]}), 201)
    backup = client.get("/api/backup").content
    ok(client.delete(f"/api/planning/grid/groups/{made['id']}"))
    assert where(grid(client), "C6") == ("fixas", None)
    ok(client.post("/api/backup/restore", files={"file": ("b.json", backup, "application/json")}, data={"confirmation": "RESTAURAR"}))
    assert where(grid(client), "C6") == ("parcelas", made["id"])
    ok(client.post("/api/reset", json={"confirmation": "APAGAR"}))
    assert grid(client)["groups"] == []


def test_deleted_series_leaves_its_group(client, db):
    from app.models import GridPlacement
    g = setup(client)
    made = ok(client.post("/api/planning/grid/groups", json={"name": "Cartão C6", "keys": [key(g, "C6")]}), 201)
    sid = next(r["series_id"] for s in g["sections"] for r in s["rows"] if r["label"] == "C6")
    assert ok(client.delete(f"/api/series/{sid}"))["removed"] > 0
    assert db.get(GridPlacement, f"s{sid}") is None
    assert section(grid(client), f"g{made['id']}")["rows"] == []
