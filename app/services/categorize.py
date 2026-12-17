"""Categorização: regras (aprendidas e manuais > IA > padrão), aprendizado com as correções e IA para o que sobrar.

Uma regra aponta para uma categoria ou marca o lançamento como transferência (pagamento de fatura, aplicação,
transferência entre contas próprias), que não conta como receita nem despesa."""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import Invalid, NotFound
from ..integrations import ai
from ..integrations.text import merchant_key, normalize_description
from ..models import Account, Category, Rule, Series, Transaction

SOURCE_RANK = {"aprendida": 0, "manual": 0, "ia": 1, "padrao": 2}
AI_RULE_CONFIDENCE = 0.9  # acima disso a resposta da IA vira regra para as próximas importações
MATCHES = ("exact", "contains")


@dataclass
class _Compiled:
    rule: Rule
    regex: re.Pattern


def _regex(pattern: str) -> re.Pattern:
    """Trecho no começo de uma palavra ('DROGA' pega 'DROGASIL'); terminado em espaço exige a palavra inteira."""
    p = normalize_description(pattern)
    tail = r"\b" if pattern.endswith(" ") else ""
    return re.compile(r"(?<![A-Z0-9])" + re.escape(p) + tail)


class RuleSet:
    def __init__(self, rules: list[Rule]):
        self.exact = {r.pattern: r for r in rules if r.match == "exact"}
        contains = [r for r in rules if r.match == "contains"]
        contains.sort(key=lambda r: (SOURCE_RANK.get(r.source, 3), -len(r.pattern.strip())))
        self.contains = [_Compiled(r, _regex(r.pattern)) for r in contains]

    def match(self, merchant: str, description: str) -> Rule | None:
        if merchant in self.exact:
            return self.exact[merchant]
        hay = f"{normalize_description(description)} | {merchant}"
        for c in self.contains:
            if c.regex.search(hay):
                return c.rule
        return None


def load_rules(db: Session) -> RuleSet:
    return RuleSet(list(db.scalars(select(Rule))))


def set_category(tx: Transaction, cat: Category | None, by: str, confidence: float | None = None) -> None:
    """Categoria e tipo andam juntos: categoria de receita faz do lançamento uma receita (o sinal do valor fica)."""
    if tx.kind == "transferencia" and tx.transfer_id and cat is None:
        return
    tx.category_id = cat.id if cat else None
    if cat is not None:
        tx.kind = cat.kind
    tx.categorized_by, tx.confidence = (by if cat else None), confidence


def apply_rules(db: Session, txs: list[Transaction], rules: RuleSet | None = None,
                cats: dict[int, Category] | None = None) -> int:
    """Aplica as regras. Regra de transferência marca o lançamento como transferência (sem categoria)."""
    rules = rules or load_rules(db)
    cats = cats if cats is not None else {c.id: c for c in db.scalars(select(Category))}
    n = 0
    for tx in txs:
        r = rules.match(tx.merchant, tx.description)
        if not r:
            continue
        if r.transfer:
            tx.kind, tx.category_id, tx.categorized_by, tx.confidence = "transferencia", None, "regra", None
        elif r.category_id in cats:
            set_category(tx, cats[r.category_id], "padrao" if r.source == "padrao" else "regra")
        else:
            continue
        r.hits = (r.hits or 0) + 1
        n += 1
    return n


def _labels(cats: list[Category]) -> dict[str, Category]:
    by_id = {c.id: c for c in cats}
    out = {}
    for c in cats:
        parent = by_id.get(c.parent_id) if c.parent_id else None
        out[f"{parent.name} > {c.name}" if parent else c.name] = c
    return out


def apply_ai(db: Session, txs: list[Transaction], client=None) -> int:
    """Categoriza por IA os lançamentos sem categoria; resposta muito confiante vira regra."""
    pending = [t for t in txs if t.category_id is None and t.kind != "transferencia"]
    if not pending or (client is None and not ai.available()):
        return 0
    cats = list(db.scalars(select(Category).where(Category.active.is_(True))))
    labels = _labels(cats)
    kinds = {a.id: a.kind for a in db.scalars(select(Account))}
    items = [{"i": i, "descricao": t.description, "valor": float(t.amount), "data": t.date.isoformat(),
              "conta": kinds.get(t.account_id, "corrente")} for i, t in enumerate(pending)]
    result = ai.categorize(items, [{"name": label, "kind": c.kind} for label, c in labels.items()], client=client)
    known = {(r.pattern, r.match) for r in db.scalars(select(Rule))}
    n = 0
    for i, (label, conf) in result.items():
        cat = labels.get(label)
        if cat is None:
            continue
        t = pending[i]
        set_category(t, cat, "ia", conf)
        n += 1
        if conf >= AI_RULE_CONFIDENCE and (t.merchant, "exact") not in known:
            db.add(Rule(pattern=t.merchant, match="exact", category_id=cat.id, source="ia"))
            known.add((t.merchant, "exact"))
    return n


def learn(db: Session, tx: Transaction, cat: Category | None, similar: bool = True) -> int:
    """Correção manual de um lançamento importado: vira regra do estabelecimento e corrige os parecidos não revisados."""
    set_category(tx, cat, "manual")
    tx.reviewed = True
    if tx.import_id is None or not tx.merchant or cat is None:
        return 0
    rule = db.scalar(select(Rule).where(Rule.pattern == tx.merchant, Rule.match == "exact"))
    if rule is None:
        db.add(Rule(pattern=tx.merchant, match="exact", category_id=cat.id, source="aprendida"))
    else:
        rule.category_id, rule.transfer, rule.source = cat.id, False, "aprendida"
    if not similar:
        return 0
    others = db.scalars(select(Transaction).where(
        Transaction.merchant == tx.merchant, Transaction.id != tx.id, Transaction.reviewed.is_(False),
        Transaction.transfer_id.is_(None))).all()
    for t in others:
        set_category(t, cat, "regra")
    return len(others)


def guess(db: Session, description: str, kind: str) -> int | None:
    """Categoria provável para o que se está digitando: último lançamento igual, uma recorrência ou as regras."""
    text = (description or "").strip()
    if len(text) < 3:
        return None
    want = normalize_description(text)
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.active.is_(True)))}
    recent = db.execute(select(Transaction.description, Transaction.category_id).where(
        Transaction.category_id.is_not(None), Transaction.kind == kind, Transaction.import_id.is_(None))
        .order_by(Transaction.id.desc()).limit(400)).all()
    for desc, cid in recent:
        if normalize_description(desc) == want and cid in cats:
            return cid
    for desc, cid in db.execute(select(Series.description, Series.category_id).where(Series.category_id.is_not(None))):
        if normalize_description(desc) == want and cid in cats and cats[cid].kind == kind:
            return cid
    rule = load_rules(db).match(merchant_key(text), text)
    if rule and rule.category_id in cats and cats[rule.category_id].kind == kind:
        return rule.category_id
    return None


# ---------------------------------------------------------------- cadastro de regras
def rules(db: Session) -> list[dict]:
    cats = {c.id: c for c in db.scalars(select(Category))}
    out = []
    for r in db.scalars(select(Rule).order_by(Rule.source != "aprendida", Rule.pattern)):
        c = cats.get(r.category_id)
        out.append({"id": r.id, "pattern": r.pattern, "match": r.match, "category_id": r.category_id,
                    "category": c.name if c else None, "transfer": r.transfer, "source": r.source, "hits": r.hits})
    return out


def save_rule(db: Session, data: dict, rule: Rule | None = None) -> Rule:
    pattern = (data.get("pattern") or "").strip()
    match = data.get("match") or "contains"
    if len(pattern) < 2:
        raise Invalid("Informe o texto que identifica o lançamento (2 letras ou mais)")
    if match not in MATCHES:
        raise Invalid("Tipo de regra inválido")
    transfer = bool(data.get("transfer"))
    cid = data.get("category_id")
    if not transfer and (cid is None or db.get(Category, cid) is None):
        raise Invalid("Escolha a categoria (ou marque como transferência)")
    pattern = normalize_description(pattern) + (" " if pattern.endswith(" ") and match == "contains" else "")
    clash = db.scalar(select(Rule).where(Rule.pattern == pattern, Rule.match == match))
    if clash is not None and clash is not rule:
        raise Invalid("Já existe uma regra com esse texto")
    rule = rule or Rule(source="manual")
    db.add(rule)
    rule.pattern, rule.match = pattern, match
    rule.transfer, rule.category_id = transfer, (None if transfer else cid)
    if rule.source == "padrao":
        rule.source = "manual"
    db.flush()
    return rule


def get_rule(db: Session, rid: int) -> Rule:
    r = db.get(Rule, rid)
    if r is None:
        raise NotFound("Regra não encontrada")
    return r


def reapply(db: Session) -> int:
    """Aplica as regras aos lançamentos importados ainda não revisados (sem mexer nos corrigidos à mão)."""
    txs = list(db.scalars(select(Transaction).where(Transaction.reviewed.is_(False), Transaction.transfer_id.is_(None),
                                                    Transaction.series_id.is_(None))))
    before = {t.id: (t.category_id, t.kind) for t in txs}
    apply_rules(db, txs)
    return sum(1 for t in txs if (t.category_id, t.kind) != before[t.id])
