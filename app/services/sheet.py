"""Planilha (.xlsx): modelo para preencher e importação de recorrências, lançamentos, empréstimos e orçamento.

As colunas são achadas pelo nome (sem diferença de acento ou maiúsculas). Também lê as abas do modelo antigo
(Previstos, Atrasos, Dívidas). Modos: "adicionar" (o que já existe igual é ignorado) e "substituir" (o que veio de
planilhas anteriores, nas abas presentes, sai antes: só o que ainda está pendente; o histórico pago fica)."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import dates
from ..core.errors import Invalid
from ..core.money import D
from ..integrations.text import strip_accents
from ..models import LIQUID_KINDS, Account, Budget, Category, ImportBatch, Series, Transaction
from . import budgets, ledger, loans, series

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
        ("Tipo", 11, "Despesa ou Receita"),
        ("Categoria", 24, "Escolha da lista"),
        ("Valor (R$)", 13, "Valor total"),
        ("Conta", 18, "Nome da conta ou cartão (vazio = conta principal)"),
        ("Pago", 8, "Sim ou Não"),
        ("Vencimento", 12, "Opcional (DD/MM/AAAA)"),
        ("Parcelas", 9, "Opcional: em quantas vezes"),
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



def _norm(s) -> str:
    return re.sub(r"\s+", " ", strip_accents(str(s or "")).lower()).strip()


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


# ---------------------------------------------------------------- modelo
def build_template(db: Session) -> bytes:
    cats = list(db.scalars(select(Category).where(Category.active.is_(True)).order_by(Category.kind, Category.name)))
    accounts = list(db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.name)))
    wb = Workbook()
    head_fill, help_fill = PatternFill("solid", fgColor="1F2937"), PatternFill("solid", fgColor="EEF2F7")
    ws0 = wb.active
    ws0.title = "Leia-me"
    lines = [
        ("Planilha de importação do Financi", True),
        ("", False),
        ("Preencha as abas que quiser e envie em Ajustes → Importar → Planilha. Abas em branco são ignoradas.", False),
        ("Recorrentes: contas e receitas que se repetem (aluguel, salário, escola, assinaturas).", False),
        ("Lançamentos: gastos e receitas avulsos, pagos ou a pagar; com Parcelas, o valor é o total e é dividido.", False),
        ("Empréstimos: consignados, financiamentos e acordos. O app gera as parcelas e calcula o saldo devedor.", False),
        ("Orçamento: limite mensal por categoria de despesa. Sem mês = vale para todo mês.", False),
        ("", False),
        ("Datas como DD/MM/AAAA; valores sempre positivos (o Tipo diz se entra ou sai).", False),
        ("Substituir: o que veio de planilhas anteriores e ainda está pendente sai antes; o que já foi pago fica.", False),
        ("A linha 2 de cada aba explica a coluna e pode ficar como está.", False),
    ]
    for i, (t, bold) in enumerate(lines, 1):
        ws0.cell(i, 1, t).font = Font(bold=bold, size=14 if i == 1 else 11)
    ws0.column_dimensions["A"].width = 115
    lists = wb.create_sheet("Listas")
    lists.sheet_state = "hidden"
    for i, c in enumerate(cats, 1):
        lists.cell(i, 1, c.name)
    for i, a in enumerate(accounts, 1):
        lists.cell(i, 2, a.name)
    cat_ref, acc_ref = f"Listas!$A$1:$A${max(1, len(cats))}", f"Listas!$B$1:$B${max(1, len(accounts))}"
    for title, cols in SHEETS.items():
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
        idx = {n: j for j, (n, _, _) in enumerate(cols, 1)}

        def add_list(col: str, formula: str, ws=ws, idx=idx) -> None:
            dv = DataValidation(type="list", formula1=formula, allow_blank=True)
            ws.add_data_validation(dv)
            letter = get_column_letter(idx[col])
            dv.add(f"{letter}3:{letter}1000")

        if "Categoria" in idx:
            add_list("Categoria", cat_ref)
        if "Conta" in idx and accounts:
            add_list("Conta", acc_ref)
        if title in ("Recorrentes", "Lançamentos"):
            add_list("Tipo", '"Despesa,Receita"')
        if title == "Recorrentes":
            add_list("Frequência", '"Todo mês,Toda semana,Todo ano"')
        if title == "Lançamentos":
            add_list("Pago", '"Sim,Não"')
        if title == "Empréstimos":
            add_list("Tipo", '"Consignado,Empréstimo,Financiamento,Cheque especial,Acordo,Outro"')
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- importação
@dataclass
class Result:
    recorrentes: int = 0
    lancamentos: int = 0
    emprestimos: int = 0
    orcamento: int = 0
    ignorados: int = 0
    removidos: int = 0
    secoes: list[str] = field(default_factory=list)
    categorias_criadas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    import_id: int | None = None


class Row(dict):
    """Valores da linha pelo nome da coluna (acento e maiúscula não importam); célula vazia = default."""

    def get(self, key, default=None):
        v = super().get(_norm(key))
        return default if v in (None, "") else v


def _rows(ws):
    header = [_norm(c.value) for c in next(ws.iter_rows(min_row=1, max_row=1))]
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
        rec = {h: v for h, v in zip(header, row, strict=False) if h}
        if not any(v not in (None, "") for v in rec.values()):
            continue
        if i == 2 and not any(isinstance(v, int | float | date) for v in rec.values()):
            continue  # linha de ajuda do modelo
        yield i, Row(rec)


class Importer:
    def __init__(self, db: Session, today: date, mode: str):
        self.db, self.today, self.mode = db, today, mode
        self.res = Result()
        cats = list(db.scalars(select(Category)))
        self.cats = {(_norm(c.name), c.kind): c for c in sorted(cats, key=lambda c: c.parent_id is None)}
        self.accounts = {_norm(a.name): a for a in db.scalars(select(Account).where(Account.active.is_(True)))}
        self._default: Account | None = None
        self.batch = ImportBatch(kind="planilha", filename="", total=0)

    def category(self, name, kind: str, where: str) -> int | None:
        if name in (None, ""):
            return None
        key = (_norm(name), kind)
        c = self.cats.get(key)
        if c is None:
            c = Category(name=str(name).strip()[:80], kind=kind, sort_order=999)
            self.db.add(c)
            self.db.flush()
            self.cats[key] = c
            self.res.categorias_criadas.append(c.name)
            self.res.avisos.append(f"{where}: categoria “{c.name}” não existia e foi criada")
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


def import_workbook(db: Session, content: bytes, filename: str, today: date, mode: str = "adicionar") -> Result:
    if mode not in ("adicionar", "substituir"):
        raise Invalid("Modo inválido: adicionar ou substituir")
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001  (arquivo corrompido ou não é xlsx)
        raise Invalid("Não consegui ler o arquivo. Envie a planilha no formato .xlsx (modelo do Financi).") from exc
    sheets = {}
    for name in wb.sheetnames:
        n = _norm(name)
        target = next((t for t in SHEETS if _norm(t) == n), None) or LEGACY.get(n)
        if target:
            sheets.setdefault(target, []).append((name, n in LEGACY))
    if not sheets:
        raise Invalid("A planilha não tem as abas do modelo (Recorrentes, Lançamentos, Empréstimos ou Orçamento).")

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
    for where, legacy, r in rows.get("Lançamentos", []):
        _guard(imp, where, lambda r=r, where=where, legacy=legacy: _entry(imp, r, where, legacy))
    for where, _legacy, r in rows.get("Empréstimos", []):
        _guard(imp, where, lambda r=r, where=where: _loan(imp, r, where))
    for where, _legacy, r in rows.get("Orçamento", []):
        _guard(imp, where, lambda r=r, where=where: _budget(imp, r, where))
    imp.batch.total = sum(len(v) for v in rows.values())
    imp.batch.new = imp.res.recorrentes + imp.res.lancamentos + imp.res.emprestimos + imp.res.orcamento
    imp.batch.duplicates = imp.res.ignorados
    if imp.res.ignorados:
        imp.res.avisos.append(f"{imp.res.ignorados} itens já existiam iguais e foram ignorados (use Substituir para atualizar)")
    imp.res.import_id = imp.batch.id
    db.flush()
    return imp.res


def _guard(imp: Importer, where: str, fn) -> None:
    try:
        with imp.db.begin_nested():
            fn()
    except (ValueError, Invalid) as exc:
        msg = exc.message if isinstance(exc, Invalid) else str(exc)
        imp.res.avisos.append(f"{where}: {msg}; linha ignorada")


def _kind(v) -> str:
    return "receita" if _norm(v).startswith("rec") else "despesa"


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
    if exists is not None and imp.mode == "adicionar":
        imp.res.ignorados += 1
        return
    series.create(imp.db, kind="recorrente", tx_kind=kind, account=acc, description=desc, amount=amount, start_date=start,
                  today=imp.today, frequency=freq, end_date=end, category_id=imp.category(r.get("Categoria"), kind, where),
                  import_id=imp.batch.id)
    imp.res.recorrentes += 1


def _entry(imp: Importer, r: Row, where: str, legacy: bool) -> None:
    desc = str(r.get("Descrição") or r.get("Nome") or "").strip()
    amount = parse_money(r.get("Valor (R$)"))
    if legacy:  # aba Atrasos do modelo antigo: despesa vencida e não paga
        month = parse_month(r.get("Mês do vencimento") or r.get("Data"))
        d = dates.day_in_month(month, parse_int(r.get("Dia do vencimento")) or 31) if month else None
        kind, paid = "despesa", False
    else:
        d = parse_date(r.get("Data"))
        kind = _kind(r.get("Tipo"))
        paid = _norm(r.get("Pago")).startswith(("s", "y", "1", "pag"))
    if not desc or not amount or not d:
        raise ValueError("faltou data, descrição ou valor")
    acc = imp.account(r.get("Conta"), where)
    parcels = parse_int(r.get("Parcelas"))
    if parcels and parcels > 1:
        exists = imp.db.scalar(select(func.count()).select_from(Series).where(
            Series.kind == "parcelado", Series.account_id == acc.id, Series.start_date == d, Series.count == parcels,
            func.lower(Series.description) == func.lower(desc)))
    else:
        exists = imp.db.scalar(select(func.count()).select_from(Transaction).where(
            Transaction.account_id == acc.id, Transaction.date == d, func.lower(Transaction.description) == func.lower(desc),
            Transaction.amount == (amount if kind == "receita" else -amount)))
    if exists and imp.mode == "adicionar":
        imp.res.ignorados += 1
        return
    data = {"kind": kind, "account_id": acc.id, "amount": amount, "description": desc, "date": d,
            "paid": paid and d <= imp.today, "due_date": parse_date(r.get("Vencimento")),
            "category_id": imp.category(r.get("Categoria"), kind, where), "notes": r.get("Observação")}
    if parcels and parcels > 1:
        data["installments"] = parcels
    created = ledger.create(imp.db, data, imp.today)
    for t in created:
        t.import_id = imp.batch.id
        if t.series_id:
            imp.db.get(Series, t.series_id).import_id = imp.batch.id
    imp.res.lancamentos += 1


def _loan(imp: Importer, r: Row, where: str) -> None:
    name = str(r.get("Nome") or "").strip()
    if not name:
        raise ValueError("sem nome")
    exists = imp.db.scalar(select(func.count()).select_from(Series).where(Series.kind == "emprestimo",
                                                                          func.lower(Series.description) == func.lower(name)))
    if exists and imp.mode == "adicionar":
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
