"""Avisos do sino: lembretes calmos e acionáveis, calculados dos dados (nada é inventado nem fica guardado).

Cada aviso tem um id estável: o aparelho guarda quais já viu e quais dispensou. Quando a situação muda (outro valor,
outra data), o id muda e o aviso volta como novo. Os tipos podem ser desligados no perfil (Ajustes > Perfil e avisos).
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.money import ZERO, D
from ..models import Transaction
from . import budgets, cards, goals, ledger, profile, reports, scope
from .insights import MONTHS, brl

WEEKEND_UP = D("1.3")  # 30% acima da média das 4 semanas anteriores
WEEKEND_MIN = D("100")


def _when(d: date, today: date) -> str:
    if d == today:
        return "hoje"
    if d == today + timedelta(days=1):
        return "amanhã"
    return f"em {d.day:02d}/{d.month:02d}"


def build(db: Session, person, today: date) -> list[dict]:
    on = profile.enabled(db)
    ids = scope.account_ids(db, person)
    out: list[dict] = []

    def add(kind, tone, icon, title, text, href, label, key):
        if on.get(kind, True):
            out.append({"id": f"{kind}:{key}", "kind": kind, "tone": tone, "icon": icon, "title": title, "text": text,
                        "href": href, "action": label})

    # atrasados (fora do cartão: a fatura tem aviso próprio)
    accs = scope.accounts(db, person)
    card_ids = [a.id for a in accs if a.is_card]
    late_q = ledger.query(db, {"person": person, "status": "atrasado"}, today)
    if card_ids:
        late_q = late_q.where(Transaction.account_id.notin_(card_ids))
    late = list(db.scalars(late_q.order_by(func.coalesce(Transaction.due_date, Transaction.date))))
    if late:
        first = late[0].due_date or late[0].date
        n = len(late)
        add("atrasos", "warn", "clock", f"{n} lançamento{'s' if n > 1 else ''} atrasado{'s' if n > 1 else ''}",
            f"O mais antigo é {late[0].description}, de {first.day:02d}/{first.month:02d}. Marque como pago ou ajuste a data.",
            "#/lancamentos?status=atrasado", "Ver atrasados", f"{n}:{first}")

    # faturas vencidas ou que vencem até amanhã
    names = {a.id: a.name for a in accs if a.is_card}
    for inv in sorted(cards.due_by(db, card_ids, today + timedelta(days=1), today), key=lambda i: i["due_date"]):
        href = f"#/contas/cartoes/{inv['account_id']}?fatura={inv['invoice_id']}"
        if inv["status"] == "vencida":
            add("atrasos", "neg", "card", f"Fatura do {names[inv['account_id']]} vencida",
                f"{brl(inv['remaining'])} a pagar desde {inv['due_date'].day:02d}/{inv['due_date'].month:02d}.",
                href, "Ver fatura", f"fatura:{inv['invoice_id']}")
        else:
            add("vencimentos", "accent", "card", f"Fatura do {names[inv['account_id']]} vence {_when(inv['due_date'], today)}",
                f"{brl(inv['remaining'])} a pagar.", href, "Ver fatura", f"fatura:{inv['invoice_id']}:{inv['due_date']}")

    # contas que vencem hoje ou amanhã
    due = func.coalesce(Transaction.due_date, Transaction.date)
    soon_q = ledger.query(db, {"person": person, "status": "pendente"}, today).where(
        due >= today, due <= today + timedelta(days=1), Transaction.kind != "transferencia")
    if card_ids:
        soon_q = soon_q.where(Transaction.account_id.notin_(card_ids))
    soon = list(db.scalars(soon_q.order_by(due, Transaction.id)))
    for d in sorted({t.due_date or t.date for t in soon}):
        day = [t for t in soon if (t.due_date or t.date) == d]
        pay = [t for t in day if t.kind == "despesa"]
        get = [t for t in day if t.kind == "receita"]
        if pay:
            total = -sum((D(t.amount) for t in pay), ZERO)
            title = f"{pay[0].description} vence {_when(d, today)}" if len(pay) == 1 else f"{len(pay)} contas vencem {_when(d, today)}"
            add("vencimentos", "accent", "calendar", title,
                f"{brl(total)} a pagar." + ("" if len(pay) == 1 else f" {', '.join(t.description for t in pay[:3])}."),
                "#/lancamentos?status=pendente", "Ver pendentes", f"{d}:{'-'.join(str(t.id) for t in pay)}")
        if get:
            total = sum((D(t.amount) for t in get), ZERO)
            title = f"{get[0].description} entra {_when(d, today)}" if len(get) == 1 else f"{len(get)} receitas previstas {_when(d, today)}"
            add("vencimentos", "pos", "in", title, f"{brl(total)} a receber. Confirme quando cair na conta.",
                "#/lancamentos?status=pendente", "Ver pendentes", f"{d}:r:{'-'.join(str(t.id) for t in get)}")

    # orçamento a partir de 75%
    m0 = dates.month_start(today)
    for a in budgets.alerts(db, m0, person, today):
        if a["over"]:
            add("orcamento", "neg", "alert", f"{a['name']} passou do limite",
                f"{brl(-a['left'])} acima de {brl(a['limit'])} neste mês.", "#/planejamento/orcamento", "Ver orçamento",
                f"{m0}:{a['category_id']}:over")
        else:
            days = f" para {a['days_left']} dia{'s' if a['days_left'] != 1 else ''}" if a["days_left"] else ""
            add("orcamento", "warn", "target", f"{a['name']}: {round(a['pct'] * 100)}% do limite",
                f"Restam {brl(a['left'])}{days}.", "#/planejamento/orcamento", "Ver orçamento", f"{m0}:{a['category_id']}")

    # metas atingidas (ainda ativas) e prazos vencidos
    for g in goals.overview(db, today):
        if not g["active"]:
            continue
        if g["missing"] <= 0:
            add("metas", "pos", "flag", f"Meta atingida: {g['name']}",
                f"Você juntou {brl(g['progress'])}. Marque como concluída ou crie a próxima.", f"#/planejamento/metas/{g['id']}",
                "Ver meta", f"{g['id']}:ok")
        elif g["late"]:
            add("metas", "warn", "flag", f"O prazo da meta {g['name']} passou",
                f"Faltam {brl(g['missing'])}. Defina um novo prazo ou faça um aporte.", f"#/planejamento/metas/{g['id']}",
                "Ver meta", f"{g['id']}:late:{g['target_date']}")

    # sobrou mais que no mês anterior (nos primeiros 10 dias do mês)
    if today.day <= 10:
        last, before = dates.add_months(m0, -1), dates.add_months(m0, -2)
        flows = reports.flows(db, before, dates.month_end(last), ids)
        z = {"receitas": ZERO, "despesas": ZERO}
        r1, r0 = flows.get(last, z), flows.get(before, z)
        left1, left0 = r1["receitas"] - r1["despesas"], r0["receitas"] - r0["despesas"]
        if r1["receitas"] > 0 and left1 > 0 and (r0["receitas"] or r0["despesas"]) and left1 > left0:
            add("poupanca", "pos", "piggy", f"Sobrou mais em {MONTHS[last.month - 1]}",
                f"{brl(left1)}, {brl(left1 - max(left0, ZERO))} a mais que em {MONTHS[before.month - 1]}. "
                "Que tal mandar uma parte para uma meta?", "#/planejamento/metas", "Ver metas", str(last))

    # fim de semana acima do normal (de segunda a quarta, sobre o último fim de semana)
    if today.weekday() <= 2:
        sat = today - timedelta(days=today.weekday() + 2)
        spent = _spent(db, ids, sat, sat + timedelta(days=1))
        past = [_spent(db, ids, sat - timedelta(weeks=k), sat - timedelta(weeks=k) + timedelta(days=1)) for k in range(1, 5)]
        avg = sum(past, ZERO) / 4
        if any(past) and spent >= avg * WEEKEND_UP and spent - avg >= WEEKEND_MIN:
            add("fim_de_semana", "warn", "calendar", "Fim de semana acima do normal",
                f"{brl(spent)} no sábado e domingo, {brl(spent - avg)} acima da média das 4 semanas anteriores.",
                f"#/relatorios?view=geral&per=semana&ref={sat}", "Ver a semana", str(sat))

    # fechamento: últimos 3 dias do mês e primeiros 3 do seguinte
    end = dates.month_end(today)
    if (end - today).days <= 2:
        left = (end - today).days
        add("fechamento", "accent", "calendar", "O mês fecha " + ("hoje" if left == 0 else "amanhã" if left == 1 else f"em {left} dias"),
            "Confira o que ainda vence, o orçamento e quanto vai sobrar.", "#/planejamento", "Ver mês a mês", str(m0))
    elif today.day <= 3:
        last = dates.add_months(m0, -1)
        add("fechamento", "accent", "chart", f"Como foi {MONTHS[last.month - 1]}?",
            "O mês fechou: veja para onde foi o dinheiro e o que mudou.", f"#/relatorios?view=geral&per=mes&ref={last}",
            "Ver resumo", str(last))

    # importados para revisar
    n = db.scalar(select(func.count()).select_from(ledger.query(db, {"person": person, "review": True}, today).subquery()))
    if n:
        add("revisar", "accent", "tag", f"{n} importado{'s' if n > 1 else ''} para revisar",
            "Confira as categorias sugeridas: as regras aprendem com as suas correções.", "#/lancamentos?review=1",
            "Revisar", str(n))
    return out


def _spent(db: Session, ids, start: date, end: date):
    q = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.kind == "despesa", Transaction.date >= start, Transaction.date <= end)
    if ids is not None:
        q = q.where(Transaction.account_id.in_(ids))
    return -D(db.scalar(q))
