"""Planilha (.xlsx): modelo para preencher, exportação dos lançamentos no mesmo formato e importação de recorrências,
lançamentos, empréstimos e orçamento.

As colunas são achadas pelo nome (sem diferença de acento ou maiúsculas). Também lê as abas do modelo antigo
(Previstos, Atrasos, Dívidas) e uma planilha qualquer com colunas Data, Descrição e Valor. Modos:
"adicionar" (o que já existe igual não se repete), "atualizar" (também aplica as linhas exportadas daqui que mudaram)
e "substituir" (o que veio de planilhas anteriores, nas abas presentes, sai antes: só o que ainda está pendente; o
histórico pago fica).

Cada linha exportada leva um Código (id do lançamento + uma assinatura): ao voltar, a linha é reconhecida mesmo que
tenha sido alterada na planilha. Linha sem código, ou com código de outro banco, é uma linha nova."""
from __future__ import annotations

import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid
from ..core.money import D
from ..integrations.text import strip_accents
from ..models import LIQUID_KINDS, Account, Budget, Category, ImportBatch, Series, Transaction
from . import budgets, categorize, ledger, loans, series

MESES = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12}
LOAN_KINDS = {"consignado": "consignado", "emprestimo": "emprestimo", "financiamento": "financiamento",
              "cheque especial": "cheque_especial", "acordo": "acordo", "outro": "outro"}
FREQ = {"todo mes": "mensal", "mensal": "mensal", "toda semana": "semanal", "semanal": "semanal", "todo ano": "anual",
        "anual": "anual"}

SHEETS: dict[str, list[tuple[str, int, str]]] = {
    "Recorrentes": [
        ("Descrição", 28, "Ex.: Aluguel, Salário, Escola"),
        ("Tipo", 11, "Despesa ou Receita"),
        ("Categoria", 24, "Escolha da lista"),
        ("Valor (R$)", 13, "Valor de cada vez"),
        ("Frequência", 13, "Todo mês, Toda semana ou Todo ano"),
        ("Início", 12, "Data da 1ª vez (DD/MM/AAAA)"),
        ("Fim", 12, "Última data (vazio = sem fim)"),
        ("Conta", 18, "Nome da conta ou cartão (vazio = conta principal)"),
    ],
    "Lançamentos": [
        ("Data", 12, "DD/MM/AAAA (competência)"),
        ("Descrição", 28, "O que foi"),
        ("Tipo", 12, "Despesa, Receita ou Estorno (devolução de uma despesa)"),
        ("Categoria", 28, "Escolha da lista"),
        ("Valor (R$)", 13, "Valor total, sempre positivo"),
        ("Conta", 18, "Nome da conta ou cartão (vazio = conta principal)"),
        ("Pago", 8, "Sim ou Não"),
        ("Vencimento", 12, "Opcional (DD/MM/AAAA)"),
        ("Parcelas", 9, "Opcional: em quantas vezes"),
        ("Observação", 26, "Opcional"),
        ("Código", 12, "Vem na exportação; deixe vazio nas linhas novas"),
    ],
    "Empréstimos": [
        ("Nome", 26, "Ex.: Consignado Banco X"),
        ("Tipo", 15, "Consignado, Empréstimo, Financiamento, Cheque especial, Acordo, Outro"),
        ("Credor", 14, "Banco ou loja"),
        ("Parcela (R$)", 12, "Valor da parcela"),
        ("Juros a.m. (%)", 11, "Ex.: 1,89"),
        ("1ª parcela", 12, "Data da 1ª parcela"),
        ("Nº de parcelas", 10, "Total de parcelas (ou a Última parcela)"),
        ("Última parcela", 12, "Mês da última parcela (AAAA-MM)"),
        ("Parcelas pagas", 10, "Vazio = as já vencidas"),
        ("Saldo devedor (sem prazo)", 14, "Só para acordo/rotativo sem nº de parcelas"),
        ("Conta", 18, "De onde saem as parcelas (vazio = conta principal)"),
    ],
    "Orçamento": [
        ("Categoria", 26, "Categoria de despesa"),
        ("Limite (R$)", 13, "Quanto pretende gastar no mês"),
        ("Mês", 11, "AAAA-MM só para um mês; vazio = todo mês"),
    ],
}
LEGACY = {"previstos": "Recorrentes", "atrasos": "Lançamentos", "dividas": "Empréstimos"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CODE = re.compile(r"(\d+)-([0-9a-f]{6})")
SAMPLE = 50  # linhas de exemplo devolvidas na prévia


def _norm(s) -> str:
    return re.sub(r"\s+", " ", strip_accents(str(s or "")).lower()).strip()


def _catkey(s) -> str:
    """Nome de categoria para comparar: "Alimentação › supermercado" = "alimentacao > supermercado"."""
    return re.sub(r"\s*[>›]\s*", " > ", _norm(s))


def entry_code(t: Transaction) -> str:
    """Código da linha exportada: o id e uma assinatura (o mesmo id em outro banco não confere)."""
    stamp = t.created_at.strftime("%Y%m%d%H%M%S") if t.created_at else ""
    return f"{t.id}-{hashlib.blake2s(f'{t.id}:{stamp}'.encode(), digest_size=3).hexdigest()}"


def category_labels(db: Session) -> dict[int, str]:
    """id → "Pai > Filho" (ou só o nome, na categoria principal)."""
    cats = {c.id: c for c in db.scalars(select(Category))}
    return {c.id: f"{cats[c.parent_id].name} > {c.name}" if c.parent_id in cats else c.name for c in cats.values()}


# ---------------------------------------------------------------- leitura de valores
def parse_money(v):
    if v is None or v == "":
        return None
    if isinstance(v, int | float):
        return abs(D(v))
    s = str(v).replace("R$", "").replace(" ", "").strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return abs(D(s))
    except Exception:  # noqa: BLE001  (texto que não é número)
        raise ValueError(f"valor inválido: {v!r}") from None


def parse_signed(v) -> Decimal | None:
    """Como parse_money, mas guarda o sinal (−50 ou (50) = negativo)."""
    if v is None or v == "":
        return None
    if isinstance(v, int | float | Decimal):
        return D(v)
    s = str(v).strip()
    negative = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")"))
    value = parse_money(s.strip("-()"))
    return -value if negative and value is not None else value


def parse_month(v) -> date | None:
    """Aceita data do Excel, 2026-11, 2026-11-05, 11/2026, 05/11/2026, nov/26 ou novembro de 2026."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime | date):
        return date(v.year, v.month, 1)
    s = _norm(v)
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", s):
        return date(int(m[1]), int(m[2]), 1)
    if m := re.fullmatch(r"(?:\d{1,2}/)?(\d{1,2})/(\d{2}|\d{4})", s):
        return date(int(m[2]) + (2000 if len(m[2]) == 2 else 0), int(m[1]), 1)
    if (m := re.fullmatch(r"([a-z]{3})[a-z]*\.?(?:\s+de)?[\s/-]+(\d{2}|\d{4})", s)) and m[1] in MESES:
        return date(int(m[2]) + (2000 if len(m[2]) == 2 else 0), MESES[m[1]], 1)
    raise ValueError(f"mês inválido: {v!r} (use AAAA-MM)")


def parse_date(v) -> date | None:
    """Data completa; se vier só o mês, o dia 1."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _norm(v)
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        return date(int(m[1]), int(m[2]), int(m[3]))
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s):
        return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1]))
    return parse_month(v)


def parse_int(v) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(str(v).replace(",", ".")))
    except ValueError:
        raise ValueError(f"número inválido: {v!r}") from None


# ---------------------------------------------------------------- modelo e exportação
TEMPLATE_INTRO = [
    ("Planilha de importação do Financi", True),
    ("", False),
    ("Preencha as abas que quiser e envie em Lançamentos → Importar (ou Ajustes → Importar). Abas em branco são ignoradas.", False),
    ("Recorrentes: contas e receitas que se repetem (aluguel, salário, escola, assinaturas).", False),
    ("Lançamentos: gastos e receitas avulsos, pagos ou a pagar; com Parcelas, o valor é o total e é dividido.", False),
    ("Empréstimos: consignados, financiamentos e acordos. O app gera as parcelas e calcula o saldo devedor.", False),
    ("Orçamento: limite mensal por categoria de despesa. Sem mês = vale para todo mês.", False),
    ("", False),
    ("Datas como DD/MM/AAAA; valores sempre positivos (o Tipo diz se entra ou sai). Estorno = devolução de uma despesa.", False),
    ("Adicionar: só entra o que ainda não está no app; importar o mesmo arquivo de novo não repete nada.", False),
    ("Substituir: o que veio de planilhas anteriores e ainda está pendente sai antes; o que já foi pago fica.", False),
    ("A linha 2 de cada aba explica a coluna e pode ficar como está.", False),
]
DATE_COLS = {"Data", "Vencimento", "Início", "Fim", "1ª parcela"}
MONEY_COLS = {"Valor (R$)", "Parcela (R$)", "Limite (R$)", "Saldo devedor (sem prazo)"}


def _book(db: Session, titles: list[str], intro: list[tuple[str, bool]], data: dict[str, list[list]] | None = None,
          active: str | None = None) -> bytes:
    """Monta a planilha: Leia-me, listas escondidas (categorias e contas) e as abas pedidas, com os dados (se houver)
    a partir da linha 3, embaixo do cabeçalho e da linha de ajuda."""
    active_ids = set(db.scalars(select(Category.id).where(Category.active.is_(True))))
    cats = sorted({label for cid, label in category_labels(db).items() if cid in active_ids}, key=_norm)
    accounts = list(db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.name)))
    wb = Workbook()
    head_fill, help_fill = PatternFill("solid", fgColor="1F2937"), PatternFill("solid", fgColor="EEF2F7")
    ws0 = wb.active
    ws0.title = "Leia-me"
    for i, (t, bold) in enumerate(intro, 1):
        ws0.cell(i, 1, t).font = Font(bold=bold, size=14 if i == 1 else 11)
    ws0.column_dimensions["A"].width = 115
    lists = wb.create_sheet("Listas")
    lists.sheet_state = "hidden"
    for i, label in enumerate(cats, 1):
        lists.cell(i, 1, label)
    for i, a in enumerate(accounts, 1):
        lists.cell(i, 2, a.name)
    cat_ref, acc_ref = f"Listas!$A$1:$A${max(1, len(cats))}", f"Listas!$B$1:$B${max(1, len(accounts))}"
    for title in titles:
        cols = SHEETS[title]
        rows = (data or {}).get(title, [])
        ws = wb.create_sheet(title)
        for j, (name, width, help_) in enumerate(cols, 1):
            h = ws.cell(1, j, name)
            h.font, h.fill = Font(bold=True, color="FFFFFF"), head_fill
            hc = ws.cell(2, j, help_)
            hc.font, hc.fill = Font(italic=True, size=9, color="4B5563"), help_fill
            hc.alignment = Alignment(wrap_text=True, vertical="top")
            ws.column_dimensions[get_column_letter(j)].width = width
        ws.row_dimensions[2].height = 40
        ws.freeze_panes = "A3"
        formats = {j: "DD/MM/YYYY" if name in DATE_COLS else "#,##0.00" for j, (name, _, _) in enumerate(cols, 1)
                   if name in DATE_COLS or name in MONEY_COLS}
        code_col = next((j for j, (name, _, _) in enumerate(cols, 1) if name == "Código"), None)
        grey = Font(color="9CA3AF", size=9)
        for values in rows:
            ws.append(values)
            r = ws.max_row
            for j, fmt in formats.items():
                ws.cell(r, j).number_format = fmt
            if code_col:
                ws.cell(r, code_col).font = grey
        idx = {n: j for j, (n, _, _) in enumerate(cols, 1)}
        last = max(1000, len(rows) + 500)

        def add_list(col: str, formula: str, ws=ws, idx=idx, last=last) -> None:
            dv = DataValidation(type="list", formula1=formula, allow_blank=True)
            ws.add_data_validation(dv)
            letter = get_column_letter(idx[col])
            dv.add(f"{letter}3:{letter}{last}")

        if "Categoria" in idx:
            add_list("Categoria", cat_ref)
        if "Conta" in idx and accounts:
            add_list("Conta", acc_ref)
        if title == "Recorrentes":
            add_list("Tipo", '"Despesa,Receita"')
            add_list("Frequência", '"Todo mês,Toda semana,Todo ano"')
        if title == "Lançamentos":
            add_list("Tipo", '"Despesa,Receita,Estorno"')
            add_list("Pago", '"Sim,Não"')
        if title == "Empréstimos":
            add_list("Tipo", '"Consignado,Empréstimo,Financiamento,Cheque especial,Acordo,Outro"')
    if active:
        wb.active = wb.sheetnames.index(active)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_template(db: Session) -> bytes:
    return _book(db, list(SHEETS), TEMPLATE_INTRO)


def entry_row(t: Transaction, accounts: dict[int, str], labels: dict[int, str]) -> list:
    """O lançamento como linha da aba Lançamentos (o inverso do que a importação lê)."""
    amount = D(t.amount)
    if t.kind == "despesa":
        tipo, value = ("Estorno", amount) if amount > 0 else ("Despesa", -amount)
    else:
        tipo, value = "Receita", amount  # receita negativa (estornada) volta negativa
    parcel = f"{t.installment_n}/{t.installment_total}" if t.installment_n and t.installment_total else None
    return [t.date, t.description, tipo, labels.get(t.category_id), value, accounts.get(t.account_id),
            "Sim" if t.paid_at else "Não", t.due_date, parcel, t.notes, entry_code(t)]


def export_entries(db: Session, filters: dict, today: date) -> tuple[bytes, int]:
    """Despesas e receitas dos filtros, na aba Lançamentos do modelo: dá para editar, acrescentar linhas e importar
    de volta. Transferências e pagamentos de fatura não entram (a planilha não cria transferências)."""
    q = ledger.query(db, filters, today).where(Transaction.kind != "transferencia").order_by(Transaction.date, Transaction.id)
    txs = list(db.scalars(q))
    accounts = {a.id: a.name for a in db.scalars(select(Account))}
    labels = category_labels(db)
    start, end = filters.get("start"), filters.get("end")
    period = (f" de {start:%d/%m/%Y} a {end:%d/%m/%Y}" if start and end else f" desde {start:%d/%m/%Y}" if start
              else f" até {end:%d/%m/%Y}" if end else "")
    n = len(txs)
    intro = [
        ("Lançamentos exportados do Financi", True),
        ("", False),
        (f"{n} {'lançamento' if n == 1 else 'lançamentos'}{period}, exportados em {today:%d/%m/%Y}. "
         "Mesmo formato da planilha de importação.", False),
        ("Para acrescentar: escreva as linhas novas no fim da aba Lançamentos, com o Código vazio, e importe em "
         "Lançamentos → Importar. O que já está no app é reconhecido e não se repete.", False),
        ("Para corrigir: mude a linha aqui e, ao importar, marque “Atualizar as alteradas”.", False),
        ("Apagar uma linha da planilha não apaga o lançamento no app.", False),
        ("Estorno = devolução de uma despesa. Parcelas como 3/10 só mostram qual parcela é.", False),
        ("Transferências e pagamentos de fatura não entram nesta planilha (use o CSV).", False),
    ]
    rows = [entry_row(t, accounts, labels) for t in txs]
    return _book(db, ["Lançamentos"], intro, {"Lançamentos": rows}, active="Lançamentos"), n


# ---------------------------------------------------------------- importação
@dataclass
class Result:
    recorrentes: int = 0
    lancamentos: int = 0
    emprestimos: int = 0
    orcamento: int = 0
    ignorados: int = 0  # já estavam no app (iguais)
    alterados: int = 0  # exportados daqui e mudados na planilha, sem aplicar (modo adicionar)
    atualizados: int = 0  # idem, aplicados (modo atualizar)
    removidos: int = 0
    secoes: list[str] = field(default_factory=list)
    categorias_criadas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    novos: list[dict] = field(default_factory=list)  # amostra dos lançamentos novos
    mudancas: list[dict] = field(default_factory=list)  # amostra das linhas alteradas
    import_id: int | None = None
    previa: bool = False


class Row(dict):
    """Valores da linha pelo nome da coluna (acento e maiúscula não importam); célula vazia = default."""

    def get(self, key, default=None):
        v = super().get(_norm(key))
        return default if v in (None, "") else v

    def first(self, *keys):
        """O primeiro valor preenchido entre colunas de nomes alternativos (Valor (R$) ou Valor…)."""
        return next((v for v in (self.get(k) for k in keys) if v is not None), None)


NUMLIKE = re.compile(r"[-+(]?\s*(r\$)?\s*[\d.,]+\)?-?")
DATELIKE = re.compile(r"\d{1,4}[/-]\d{1,2}([/-]\d{1,4})?")


def _is_data(v) -> bool:
    if isinstance(v, int | float | Decimal | date):
        return True
    s = _norm(v)
    return bool(NUMLIKE.fullmatch(s) or DATELIKE.fullmatch(s))


def _rows(ws):
    first = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
    if first is None:
        return
    header = [_norm(v) for v in first]
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
        rec = {h: v for h, v in zip(header, row, strict=False) if h}
        if not any(v not in (None, "") for v in rec.values()):
            continue
        if i == 2 and not any(_is_data(v) for v in rec.values() if v not in (None, "")):
            continue  # linha de ajuda do modelo
        yield i, Row(rec)


class Importer:
    def __init__(self, db: Session, today: date, mode: str):
        self.db, self.today, self.mode = db, today, mode
        self.res = Result()
        cats = list(db.scalars(select(Category)))
        by_id = {c.id: c for c in cats}
        self.cats: dict[tuple[str, str], Category] = {}
        for c in sorted(cats, key=lambda c: c.parent_id is None):  # com o mesmo nome, a principal vence
            self.cats[(_catkey(c.name), c.kind)] = c
        for c in cats:
            if c.parent_id and (p := by_id.get(c.parent_id)):
                self.cats[(_catkey(f"{p.name} > {c.name}"), c.kind)] = c
        self.labels = category_labels(db)
        self.accounts = {_norm(a.name): a for a in db.scalars(select(Account).where(Account.active.is_(True)))}
        self._default: Account | None = None
        self.batch = ImportBatch(kind="planilha", filename="", total=0)
        self.seen: Counter = Counter()  # lançamentos do app já casados com uma linha
        self.claimed: set[int] = set()  # lançamentos já ligados a uma linha pelo código
        self._codes: dict[str, Transaction | None] = {}

    def find_category(self, name, kind: str) -> Category | None:
        return self.cats.get((_catkey(name), kind)) if name not in (None, "") else None

    def category(self, name, kind: str, where: str) -> int | None:
        if name in (None, ""):
            return None
        c = self.find_category(name, kind)
        if c is None:
            parts = [p.strip() for p in re.split(r"[>›]", str(name)) if p.strip()] or [str(name).strip()]
            parent = self.find_category(parts[0], kind) if len(parts) > 1 else None
            if len(parts) > 1 and parent is None:
                parent = Category(name=parts[0][:80], kind=kind, sort_order=999)
                self.db.add(parent)
                self.db.flush()
                self.cats[(_catkey(parent.name), kind)] = parent
                self.labels[parent.id] = parent.name
            if parent is not None and parent.parent_id is not None:
                parent = None  # só dois níveis: fica como categoria principal
            c = Category(name=parts[-1][:80], kind=kind, parent_id=parent.id if parent else None, sort_order=999)
            self.db.add(c)
            self.db.flush()
            label = f"{parent.name} > {c.name}" if parent else c.name
            self.cats[(_catkey(name), kind)] = self.cats[(_catkey(label), kind)] = c
            self.labels[c.id] = label
            self.res.categorias_criadas.append(label)
            self.res.avisos.append(f"{where}: categoria “{label}” não existia e foi criada")
        return c.id

    def default_account(self) -> Account:
        if self._default is None:
            used = dict(self.db.execute(select(Transaction.account_id, func.count()).group_by(Transaction.account_id)).all())
            liquid = [a for a in self.accounts.values() if a.kind in LIQUID_KINDS]
            if liquid:
                self._default = max(liquid, key=lambda a: (a.kind == "corrente", used.get(a.id, 0), -a.id))
            else:
                self._default = Account(name="Conta principal", kind="corrente", opening_balance=0)
                self.db.add(self._default)
                self.db.flush()
                self.res.avisos.append("Nenhuma conta cadastrada: criada a “Conta principal”")
        return self._default

    def account(self, name, where: str, liquid_only: bool = False) -> Account:
        if name in (None, ""):
            return self.default_account()
        acc = self.accounts.get(_norm(name))
        if acc is None or (liquid_only and acc.kind not in LIQUID_KINDS):
            fallback = self.default_account()
            self.res.avisos.append(f"{where}: conta “{name}” não encontrada; usada {fallback.name}")
            return fallback
        return acc

    def prefetch(self, entries: list) -> None:
        """Carrega de uma vez os lançamentos das linhas com código (em vez de uma consulta por linha)."""
        ids = sorted({int(m[1]) for _, legacy, r in entries if not legacy
                      and (m := CODE.fullmatch(str(r.get("Código") or "").strip().lower()))})
        for i in range(0, len(ids), 900):
            list(self.db.scalars(select(Transaction).where(Transaction.id.in_(ids[i:i + 900]))))

    def by_code(self, raw) -> Transaction | None:
        """O lançamento da linha exportada daqui (código confere e não é transferência)."""
        if raw in (None, ""):
            return None
        key = str(raw).strip().lower()
        if key not in self._codes:
            m = CODE.fullmatch(key)
            tx = self.db.get(Transaction, int(m[1])) if m else None
            ok = tx is not None and tx.transfer_id is None and tx.kind != "transferencia" and entry_code(tx) == key
            self._codes[key] = tx if ok else None
        return self._codes[key]


def _sheets(wb) -> dict[str, list[tuple[str, bool]]]:
    """Abas do modelo (ou do modelo antigo); sem nenhuma, a aba que tiver Data e Valor vira Lançamentos."""
    sheets: dict[str, list[tuple[str, bool]]] = {}
    for name in wb.sheetnames:
        n = _norm(name)
        target = next((t for t in SHEETS if _norm(t) == n), None) or LEGACY.get(n)
        if target:
            sheets.setdefault(target, []).append((name, n in LEGACY))
    if not sheets:
        for name in wb.sheetnames:
            if not hasattr(wb[name], "iter_rows"):
                continue  # aba de gráfico
            first = next(wb[name].iter_rows(min_row=1, max_row=1, values_only=True), ())
            header = {_norm(v) for v in first if v not in (None, "")}
            if "data" in header and header & {"valor", "valor (r$)"}:
                sheets.setdefault("Lançamentos", []).append((name, False))
    return sheets


def import_workbook(db: Session, content: bytes, filename: str, today: date, mode: str = "adicionar") -> Result:
    if mode not in ("adicionar", "atualizar", "substituir"):
        raise Invalid("Modo inválido: adicionar, atualizar ou substituir")
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001  (arquivo corrompido ou não é xlsx)
        raise Invalid("Não consegui ler o arquivo. Envie a planilha no formato .xlsx (Excel ou Google Planilhas: "
                      "Arquivo → Baixar → .xlsx).") from exc
    sheets = _sheets(wb)
    if not sheets:
        raise Invalid("Não achei lançamentos na planilha: use o modelo (abas Lançamentos, Recorrentes, Empréstimos ou "
                      "Orçamento) ou uma aba com as colunas Data, Descrição e Valor.")

    imp = Importer(db, today, mode)
    imp.batch.filename = filename[:255]
    db.add(imp.batch)
    db.flush()
    rows = {t: [(f"{name}, linha {i}", legacy, r) for name, legacy in lst for i, r in _rows(wb[name])] for t, lst in sheets.items()}
    imp.res.secoes = [t for t, r in rows.items() if r]
    if mode == "substituir":
        _remove_previous(db, imp, set(imp.res.secoes))
    for where, legacy, r in rows.get("Recorrentes", []):
        _guard(imp, where, lambda r=r, where=where, legacy=legacy: _recurring(imp, r, where, legacy))
    # as linhas que voltam com código primeiro (e, entre elas, as iguais ao app): assim uma linha copiada, com ou sem
    # o código, conta como nova e não "toma" o lançamento da original
    imp.prefetch(rows.get("Lançamentos", []))
    entries = sorted(rows.get("Lançamentos", []), key=lambda x: _order(imp, x[2], x[1]))
    for where, legacy, r in entries:
        _guard(imp, where, lambda r=r, where=where, legacy=legacy: _entry(imp, r, where, legacy))
    order = {where: i for i, (where, _, _) in enumerate(rows.get("Lançamentos", []))}
    imp.res.novos.sort(key=lambda n: order.get(n["linha"], 0))  # na prévia, na ordem da planilha
    imp.res.mudancas.sort(key=lambda n: order.get(n["linha"], 0))
    for where, _legacy, r in rows.get("Empréstimos", []):
        _guard(imp, where, lambda r=r, where=where: _loan(imp, r, where))
    for where, _legacy, r in rows.get("Orçamento", []):
        _guard(imp, where, lambda r=r, where=where: _budget(imp, r, where))
    imp.batch.total = sum(len(v) for v in rows.values())
    imp.batch.new = imp.res.recorrentes + imp.res.lancamentos + imp.res.emprestimos + imp.res.orcamento
    imp.batch.duplicates = imp.res.ignorados
    if not imp.res.lancamentos and not imp.res.recorrentes and not imp.res.emprestimos:
        db.delete(imp.batch)  # nada criado: não há o que desfazer (nem histórico vazio)
    else:
        imp.res.import_id = imp.batch.id
    db.flush()
    return imp.res


def preview_workbook(db: Session, content: bytes, filename: str, today: date, mode: str = "adicionar") -> Result:
    """Faz a importação e desfaz tudo: o que entraria, o que já está no app, o que mudou e os avisos."""
    try:
        res = import_workbook(db, content, filename, today, mode)
    finally:
        db.rollback()
    res.previa, res.import_id = True, None
    return res


def _guard(imp: Importer, where: str, fn) -> None:
    try:
        with imp.db.begin_nested():
            fn()
    except (ValueError, Invalid) as exc:
        msg = exc.message if isinstance(exc, Invalid) else str(exc)
        imp.res.avisos.append(f"{where}: {msg}; linha ignorada")


def _kind(v) -> str:
    return "receita" if _norm(v).startswith("rec") else "despesa"


def _entry_kind(tipo, value: Decimal | None) -> tuple[str, Decimal | None]:
    """Tipo e valor com o sinal do app: despesa sai (−), receita entra (+), estorno é a despesa que volta (+).
    Valor negativo numa despesa conta como despesa (muita gente escreve gasto com sinal de menos)."""
    t = _norm(tipo)
    if t.startswith("transf"):
        raise ValueError("transferência não entra pela planilha (lance pelo app ou importe o extrato)")
    if t.startswith(("estorno", "devol")):
        return "despesa", abs(value) if value is not None else None
    if t.startswith("rec"):
        return "receita", value
    return "despesa", -abs(value) if value is not None else None


def _brl(v) -> str:
    return f"{D(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _dmy(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "vazio"


def _parcels(v) -> int | None:
    """Parcelas: "3" (em quantas vezes) ou "3/10" (qual parcela é, como na exportação: a linha entra como está)."""
    if isinstance(v, str) and re.fullmatch(r"\s*\d+\s*/\s*\d+\s*", v):
        return None
    return parse_int(v)


def _entry(imp: Importer, r: Row, where: str, legacy: bool) -> None:
    desc = str(r.first("Descrição", "Histórico", "Nome") or "").strip()
    if legacy:  # aba Atrasos do modelo antigo: despesa vencida e não paga
        month = parse_month(r.get("Mês do vencimento") or r.get("Data"))
        d = dates.day_in_month(month, parse_int(r.get("Dia do vencimento")) or 31) if month else None
        amount = parse_money(r.get("Valor (R$)"))
        kind, signed, paid = "despesa", -amount if amount else None, False
    else:
        d = parse_date(r.get("Data"))
        kind, signed = _entry_kind(r.get("Tipo"), parse_signed(r.first("Valor (R$)", "Valor")))
        paid = _norm(r.first("Pago", "Situação")).startswith(("s", "y", "1", "pag"))
    if not desc or not signed or not d:
        raise ValueError("faltou data, descrição ou valor")
    notes = str(r.first("Observação", "Observações") or "").strip() or None
    due = parse_date(r.get("Vencimento"))
    tx = None if legacy else imp.by_code(r.get("Código"))
    if tx is not None and tx.id not in imp.claimed:
        return _sync(imp, tx, {"kind": kind, "signed": signed, "date": d, "description": desc[:255], "notes": notes,
                               "due": due, "paid": paid, "category": r.first("Categoria"), "account": r.first("Conta", "Cartão")},
                     where)

    acc = imp.account(r.first("Conta", "Cartão"), where)
    amount = abs(signed)
    parcels = _parcels(r.get("Parcelas"))
    if parcels and parcels > 1:
        if signed > 0 and kind == "despesa" or signed < 0 and kind == "receita":
            raise ValueError("estorno não é parcelado")
        exists = imp.db.scalar(select(func.count()).select_from(Series).where(
            Series.kind == "parcelado", Series.account_id == acc.id, Series.start_date == d, Series.count == parcels,
            func.lower(Series.description) == func.lower(desc)))
        if exists and imp.mode != "substituir":
            imp.res.ignorados += 1
            return
    else:
        # o mesmo lançamento pode aparecer duas vezes (dois cafés no mesmo dia): conta quantos o app já tem
        key = (acc.id, d, desc.lower(), signed)
        existing = imp.db.scalar(select(func.count()).select_from(Transaction).where(
            Transaction.account_id == acc.id, Transaction.date == d, func.lower(Transaction.description) == func.lower(desc),
            Transaction.amount == signed, or_(Transaction.import_id.is_(None), Transaction.import_id != imp.batch.id)))
        if imp.seen[key] < existing and imp.mode != "substituir":
            imp.seen[key] += 1
            imp.res.ignorados += 1
            return
        imp.seen[key] += 1
    cat_id = imp.category(r.get("Categoria"), kind, where) or categorize.guess(imp.db, desc, kind)
    data = {"kind": kind, "account_id": acc.id, "amount": amount, "description": desc, "date": d,
            "paid": paid and d <= imp.today, "due_date": due, "category_id": cat_id, "notes": notes}
    if parcels and parcels > 1:
        data["installments"] = parcels
    created = ledger.create(imp.db, data, imp.today)
    for t in created:
        t.import_id = imp.batch.id
        if (t.amount > 0) != (signed > 0):  # estorno: a despesa que volta (ou a receita estornada)
            t.amount = -t.amount
        if t.series_id:
            imp.db.get(Series, t.series_id).import_id = imp.batch.id
    imp.res.lancamentos += 1
    if len(imp.res.novos) < SAMPLE:
        imp.res.novos.append({"linha": where, "data": d.isoformat(), "descricao": desc, "tipo": kind, "valor": float(signed),
                              "categoria": imp.labels.get(cat_id), "conta": acc.name, "parcelas": parcels})


def _order(imp: Importer, r: Row, legacy: bool) -> tuple[int, int]:
    tx = None if legacy else imp.by_code(r.get("Código"))
    if tx is None:
        return (1, 1)
    try:
        same = (parse_date(r.get("Data")) == tx.date and str(r.first("Descrição", "Histórico", "Nome") or "").strip() == tx.description
                and _entry_kind(r.get("Tipo"), parse_signed(r.first("Valor (R$)", "Valor")))[1] == D(tx.amount))
    except ValueError:
        same = False
    return (0, 0 if same else 1)


def _sync(imp: Importer, tx: Transaction, f: dict, where: str) -> None:
    """Linha que voltou com código: igual ao app, nada a fazer; mudou, aplica (modo atualizar) ou só conta."""
    imp.claimed.add(tx.id)
    changes: dict = {}
    said: list[str] = []
    if f["kind"] != tx.kind:
        changes["kind"] = f["kind"]
        said.append(f"tipo: {tx.kind} → {f['kind']}")
    if D(f["signed"]) != D(tx.amount):
        changes["amount"] = abs(f["signed"])
        said.append(f"valor: {_brl(abs(tx.amount))} → {_brl(abs(f['signed']))}")
    if f["date"] != tx.date:
        changes["date"] = f["date"]
        said.append(f"data: {_dmy(tx.date)} → {_dmy(f['date'])}")
    if f["description"] != tx.description:
        changes["description"] = f["description"]
        said.append(f"descrição: {tx.description} → {f['description']}")
    cat = imp.find_category(f["category"], f["kind"])
    if (f["category"] is not None and cat is None) or (cat.id if cat else None) != tx.category_id:
        changes["category_id"] = f["category"]  # resolvida (ou criada) só se for aplicar
        said.append(f"categoria: {imp.labels.get(tx.category_id) or 'sem categoria'} → {f['category'] or 'sem categoria'}")
    acc = imp.db.get(Account, tx.account_id)
    if f["account"] is not None and _norm(f["account"]) != _norm(acc.name):  # a mesma (mesmo arquivada) não muda
        other = imp.accounts.get(_norm(f["account"]))
        if other is None:
            imp.res.avisos.append(f"{where}: conta “{f['account']}” não encontrada; mantida {acc.name}")
        elif other.id != acc.id:
            changes["account_id"] = other.id
            said.append(f"conta: {acc.name} → {other.name}")
            acc = other
    if not acc.is_card:
        if f["due"] != tx.due_date:
            changes["due_date"] = f["due"]
            said.append(f"vencimento: {_dmy(tx.due_date)} → {_dmy(f['due'])}")
        want = f["paid"] and f["date"] <= imp.today
        if want != (tx.paid_at is not None):
            changes["paid"] = want
            said.append("pago" if want else "não pago")
    if f["notes"] != (tx.notes or None):
        changes["notes"] = f["notes"]
        said.append("observação")

    if changes and imp.mode != "adicionar":
        if "category_id" in changes:
            changes["category_id"] = imp.category(f["category"], f["kind"], where)
        if changes.get("paid"):
            changes["paid_at"] = f["date"]
        ledger.update(imp.db, tx.id, changes, imp.today, "one")
        if (D(tx.amount) > 0) != (f["signed"] > 0):  # virou (ou deixou de ser) estorno
            tx.amount = -tx.amount
        imp.db.flush()
        imp.res.atualizados += 1
    elif changes:
        imp.res.alterados += 1
    else:
        imp.res.ignorados += 1
    imp.seen[(tx.account_id, tx.date, tx.description.lower(), D(tx.amount))] += 1
    if changes and len(imp.res.mudancas) < SAMPLE:
        imp.res.mudancas.append({"linha": where, "id": tx.id, "descricao": tx.description, "data": tx.date.isoformat(),
                                 "mudou": said})


def _recurring(imp: Importer, r: Row, where: str, legacy: bool) -> None:
    desc = str(r.get("Descrição") or r.get("Nome") or "").strip()
    amount = parse_money(r.get("Valor (R$)"))
    kind = _kind(r.get("Tipo"))
    if legacy:  # modelo antigo: início/fim em meses e dia do vencimento à parte
        month = parse_month(r.get("Início"))
        day = parse_int(r.get("Dia do vencimento")) or 31
        start = dates.day_in_month(month, day) if month else None
        end_month = parse_month(r.get("Fim"))
        end = dates.day_in_month(end_month, day) if end_month else None
        once = _norm(r.get("Frequência")).startswith(("uma", "unic", "pont"))
        if once and start:
            return _entry(imp, Row({"data": start, "descricao": desc, "tipo": kind, "categoria": r.get("Categoria"),
                                    "valor (r$)": amount, "pago": "nao"}), where, False)
        freq = "mensal"
    else:
        start, end = parse_date(r.get("Início")), parse_date(r.get("Fim"))
        freq = FREQ.get(_norm(r.get("Frequência")) or "todo mes")
        if freq is None:
            raise ValueError(f"frequência inválida: {r.get('Frequência')!r}")
    if not desc or not amount or not start:
        raise ValueError("faltou descrição, valor ou início")
    acc = imp.account(r.get("Conta"), where)
    exists = imp.db.scalar(select(Series).where(Series.kind == "recorrente", Series.account_id == acc.id,
                                                func.lower(Series.description) == func.lower(desc), Series.amount == amount,
                                                Series.start_date == start))
    if exists is not None and imp.mode != "substituir":
        imp.res.ignorados += 1
        return
    series.create(imp.db, kind="recorrente", tx_kind=kind, account=acc, description=desc, amount=amount, start_date=start,
                  today=imp.today, frequency=freq, end_date=end, category_id=imp.category(r.get("Categoria"), kind, where),
                  import_id=imp.batch.id)
    imp.res.recorrentes += 1


def _loan(imp: Importer, r: Row, where: str) -> None:
    name = str(r.get("Nome") or "").strip()
    if not name:
        raise ValueError("sem nome")
    exists = imp.db.scalar(select(func.count()).select_from(Series).where(Series.kind == "emprestimo",
                                                                          func.lower(Series.description) == func.lower(name)))
    if exists and imp.mode != "substituir":
        imp.res.ignorados += 1
        return
    first = parse_date(r.get("1ª parcela"))
    total = parse_int(r.get("Nº de parcelas"))
    last = parse_month(r.get("Última parcela"))
    if first and not total and last:
        total = dates.months_between(first, last) + 1
    rate = r.get("Juros a.m. (%)")
    if isinstance(rate, int | float) and 0 < rate < 0.5:  # veio como fração (0,0189)
        rate = rate * 100
    data = {"name": name, "loan_kind": LOAN_KINDS.get(_norm(r.get("Tipo")), "emprestimo"), "creditor": r.get("Credor"),
            "installment": parse_money(r.get("Parcela (R$)")), "monthly_rate": parse_money(rate) if rate not in (None, "") else None,
            "first_due": first, "total": total, "paid_count": parse_int(r.get("Parcelas pagas")),
            "balance": parse_money(r.get("Saldo devedor (sem prazo)")),
            "account_id": imp.account(r.get("Conta"), where, liquid_only=True).id}
    loan = loans.create(imp.db, data, imp.today)
    s = loan.series
    s.import_id = imp.batch.id
    for t in series.occurrences(imp.db, s):
        t.import_id = imp.batch.id
    imp.res.emprestimos += 1


def _budget(imp: Importer, r: Row, where: str) -> None:
    amount = parse_money(r.get("Limite (R$)") or r.get("Valor (R$)"))
    if not r.get("Categoria") or amount is None:
        raise ValueError("faltou categoria ou limite")
    budgets.set_limit(imp.db, imp.category(r.get("Categoria"), "despesa", where), amount, parse_month(r.get("Mês")))
    imp.res.orcamento += 1


def _remove_previous(db: Session, imp: Importer, sections: set[str]) -> None:
    """Modo substituir: o que veio de planilhas e ainda não aconteceu sai (as abas presentes nesta planilha)."""
    previous = list(db.scalars(select(ImportBatch.id).where(ImportBatch.kind == "planilha", ImportBatch.id != imp.batch.id)))
    n = 0
    if previous:
        kinds = {"Recorrentes": ["recorrente"], "Empréstimos": ["emprestimo"], "Lançamentos": ["parcelado"]}
        wanted = [k for sec, ks in kinds.items() if sec in sections for k in ks]
        for s in db.scalars(select(Series).where(Series.import_id.in_(previous), Series.kind.in_(wanted))):
            occ = series.occurrences(db, s)
            pending = [t for t in occ if t.paid_at is None]
            for t in pending:
                db.delete(t)
            n += len(pending)
            if len(pending) == len(occ):  # nada pago: a série (e o empréstimo) sai inteira
                db.delete(s)
            else:
                s.end_date = imp.today
        if "Lançamentos" in sections:
            for t in db.scalars(select(Transaction).where(Transaction.import_id.in_(previous), Transaction.series_id.is_(None),
                                                          Transaction.paid_at.is_(None))):
                db.delete(t)
                n += 1
    if "Orçamento" in sections:
        for b in db.scalars(select(Budget)):
            db.delete(b)
    db.flush()
    imp.res.removidos = n
