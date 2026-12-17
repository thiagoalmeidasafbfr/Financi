"""Assistente: responde perguntas sobre o dinheiro usando só os dados do app.

O servidor monta um retrato compacto dos dados (contas, mês atual, últimos meses, orçamento, metas, dívidas,
pendentes e lançamentos recentes) e manda junto com a conversa para a IA (integrations.ai.chat). Nada fica
guardado: a conversa vive no aparelho e vem inteira a cada pergunta.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid
from ..core.money import ZERO
from ..integrations import ai
from ..models import Transaction
from . import budgets, cards, goals, insights, ledger, loans, reports, scope

RECENT_DAYS = 90
RECENT_MAX = 300
MAX_TURNS = 20
MAX_CHARS = 2000


def _num(v):
    if isinstance(v, Decimal):
        return float(round(v, 2))
    return v


def snapshot(db: Session, person, today: date) -> dict:
    """O retrato dos dados que a IA recebe (o mesmo filtro por pessoa da tela)."""
    cats = scope.categories(db)
    cname = lambda cid: cats[cid].name if cid in cats else "Sem categoria"  # noqa: E731
    accs = scope.accounts(db, person)
    bal = ledger.balances(db, accs)
    card_list = [a for a in accs if a.is_card]
    m0 = dates.month_start(today)

    month = insights.overview(db, person, "mes", today, today)
    flows = reports.flows(db, dates.add_months(m0, -6), dates.month_end(m0), scope.account_ids(db, person))
    budget = budgets.month_view(db, m0, person, today)
    loan_data = loans.overview(db, person, today)

    due = select(Transaction).where(Transaction.paid_at.is_(None), Transaction.kind != "transferencia",
                                     Transaction.date <= today + timedelta(days=30))
    ids = scope.account_ids(db, person)
    if ids is not None:
        due = due.where(Transaction.account_id.in_(ids))
    pending = list(db.scalars(due.order_by(Transaction.date).limit(60)))

    recent_q = select(Transaction).where(Transaction.date >= today - timedelta(days=RECENT_DAYS), Transaction.date <= today)
    if ids is not None:
        recent_q = recent_q.where(Transaction.account_id.in_(ids))
    recent = list(db.scalars(recent_q.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(RECENT_MAX)))
    names = {a.id: a.name for a in scope.accounts(db, None, active_only=False)}

    return {
        "hoje": today.isoformat(),
        "filtro": "todas as contas" if scope.normalize(person) == scope.ALL else f"pessoa {person}",
        "contas": [{"nome": a.name, "tipo": a.kind, "saldo": _num(bal[a.id])} for a in accs if not a.is_card],
        "cartoes": [{"nome": c["name"], "fatura_atual": _num(c["current"]["total"]), "vence": str(c["current"]["due_date"]),
                     "faturas_fechadas_a_pagar": _num(sum((i["remaining"] for i in c["to_pay"]), ZERO)),
                     "limite_disponivel": _num(c["limit_available"])} for c in cards.overview(db, card_list, today)],
        "mes_atual": {
            "periodo": month["label"], "receitas": _num(month["receitas"]), "despesas": _num(month["despesas"]),
            "sobra": _num(month["resultado"]), "taxa_poupanca": month["poupanca"], "media_gasto_por_dia": _num(month["media_dia"]),
            "ate_hoje": {k: _num(v) for k, v in month["to_date"].items()},
            "mes_anterior_ate_o_mesmo_dia": {"receitas": _num(month["previous"]["receitas"]),
                                             "despesas": _num(month["previous"]["despesas"])},
            "categorias": [{"nome": c["name"], "total": _num(c["total"]), "ate_hoje": _num(c["to_date"]),
                            "mes_anterior_mesmo_ponto": _num(c["previous"])} for c in month["categories"]],
            "insights": [f"{i['title']}: {i['text']}" for i in month["insights"]],
            "maiores_gastos": [{"descricao": t["description"], "valor": _num(t["amount"]), "data": str(t["date"]),
                                "categoria": t["category"]} for t in month["largest"]],
        },
        "contas_fixas_por_mes": [{"descricao": r["description"], "por_mes": _num(r["per_month"]), "categoria": r["category"]}
                                 for r in month["recurring"]],
        "ultimos_meses": [{"mes": m.strftime("%Y-%m"), "receitas": _num(v["receitas"]), "despesas": _num(v["despesas"])}
                          for m, v in sorted(flows.items())],
        "orcamento_do_mes": [{"categoria": r["name"], "limite": _num(r["limit"]), "gasto": _num(r["spent"])}
                             for r in budget["rows"] if r["limit"] is not None],
        "metas": [{"nome": g["name"], "valor": _num(g["target"]), "guardado": _num(g["progress"]), "falta": _num(g["missing"]),
                   "prazo": str(g["target_date"]) if g["target_date"] else None, "por_mes_para_o_prazo": _num(g["monthly_needed"]),
                   "ativa": g["active"]} for g in goals.overview(db, today)],
        "sobra_media_mensal": _num(goals.capacity(db, today)["media_sobra"]),
        "dividas": [{"nome": x["name"], "saldo_devedor": _num(x["balance"]), "parcela": _num(x["installment"]),
                     "juros_ao_mes_pct": x["monthly_rate"], "parcelas_restantes": x["remaining"]}
                    for x in loan_data["loans"] if x["active"]],
        "pendentes_ate_30_dias": [{"data": str(t.due_date or t.date), "descricao": t.description, "tipo": t.kind,
                                   "valor": _num(abs(t.amount)), "atrasado": (t.due_date or t.date) < today} for t in pending],
        "lancamentos_recentes": {
            "colunas": ["data", "tipo", "descricao", "categoria", "valor", "conta", "pago"],
            "linhas": [[str(t.date), t.kind, t.description, cname(t.category_id) if t.category_id else "", _num(t.amount),
                        names.get(t.account_id, ""), t.paid_at is not None] for t in recent],
        },
    }


def _clean(messages: list[dict]) -> list[dict]:
    """Só texto, papéis alternados, começando pelo usuário; as últimas MAX_TURNS mensagens."""
    out: list[dict] = []
    for m in messages[-MAX_TURNS:]:
        role, text = m.get("role"), (m.get("content") or "").strip()[:MAX_CHARS]
        if role not in ("user", "assistant") or not text:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + text
        else:
            out.append({"role": role, "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise Invalid("Escreva uma pergunta")
    return out


def answer(db: Session, person, messages: list[dict], today: date, client=None) -> dict:
    if client is None and not ai.available():
        raise Invalid("O assistente precisa da chave ANTHROPIC_API_KEY no servidor")
    data = json.dumps(snapshot(db, person, today), ensure_ascii=False, default=str)
    return {"reply": ai.chat(data, _clean(messages), client=client)}
