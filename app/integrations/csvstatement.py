"""Leitura de extratos e faturas em CSV, como os bancos (e as planilhas) exportam.

Não há padrão: separador (; , tab |), codificação, linhas antes da tabela, nomes e ordem das colunas variam de banco
para banco. O leitor descobre sozinho o que consegue e devolve também o que descobriu, para a tela mostrar e deixar
corrigir antes de importar:
- colunas pelo nome (data, descrição/histórico, valor, ou crédito e débito separados, tipo D/C, saldo) e, sem
  cabeçalho, pelo conteúdo;
- datas dd/mm/aaaa, dd/mm/aa, aaaa-mm-dd (com ou sem hora); mm/dd/aaaa quando o arquivo deixa claro;
- valores 1.234,56 · -1234.56 · R$ 1.234,56 · (12,00) · 12,00 D / 12,00 C;
- linhas de saldo e de total ("SALDO ANTERIOR", "S A L D O", "Total") ficam de fora; o saldo mais recente que
  aparecer (numa coluna de saldo ou numa dessas linhas) é devolvido, como o OFX faz.
O sinal segue o arquivo: positivo entra, negativo sai. Faturas que trazem as compras positivas são invertidas por
quem importa (a tela sugere quando o arquivo é de cartão)."""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date

from .text import normalize_description, strip_accents

DELIMITERS = (";", ",", "\t", "|")
SAMPLE = 400  # linhas olhadas para descobrir o formato


class CSVError(ValueError):
    pass


@dataclass
class Columns:
    """Papel de cada coluna (índice a partir de 0). Valor em uma coluna (amount) ou em duas (credit e debit)."""
    date: int | None = None
    description: list[int] = field(default_factory=list)
    amount: int | None = None
    credit: int | None = None
    debit: int | None = None
    type: int | None = None  # D/C, Débito/Crédito, Saída/Entrada
    balance: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class CSVRow:
    date: date
    amount: float
    description: str
    dedupe_key: str = ""


@dataclass
class CSVStatement:
    delimiter: str
    headers: list[str]
    has_header: bool
    columns: Columns
    decimal: str
    transactions: list[CSVRow] = field(default_factory=list)
    skipped: int = 0
    balance: float | None = None
    balance_date: date | None = None

    @property
    def start(self) -> date | None:
        return min((t.date for t in self.transactions), default=None)

    @property
    def end(self) -> date | None:
        return max((t.date for t in self.transactions), default=None)

    @property
    def mostly_positive(self) -> bool:
        """Mais valores positivos que negativos: jeito de fatura de cartão que traz as compras positivas."""
        pos = sum(1 for t in self.transactions if t.amount > 0)
        return pos > len(self.transactions) - pos


# ---------------------------------------------------------------- texto, datas e valores
def decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(s or "").lower()).strip()


_YMD = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
_XYZ = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$")


def _date_parts(text: str) -> tuple[int, int, int, bool] | None:
    """(a, b, ano, é_ano_primeiro). Ignora hora ('2026-10-05 14:30:00', '2026-10-05T14:30')."""
    t = (text or "").strip().split(" ")[0].split("T")[0]
    m = _YMD.match(t)
    if m:
        return int(m.group(2)), int(m.group(3)), int(m.group(1)), True
    m = _XYZ.match(t)
    if m:
        y = int(m.group(3))
        return int(m.group(1)), int(m.group(2)), (2000 + y if y < 100 else y), False
    return None


def parse_date(text: str, month_first: bool = False) -> date | None:
    p = _date_parts(text)
    if p is None:
        return None
    a, b, y, ymd = p
    month, day = (a, b) if ymd or month_first else (b, a)
    try:
        return date(y, month, day)
    except ValueError:
        return None


_NUM = re.compile(r"^[+\-]?\d[\d.,]*$")


def parse_number(text: str, decimal: str | None = None) -> float | None:
    """'R$ -1.234,56' → -1234.56; '(12,00)' e '12,00 D' → -12.0; '12,00 C' → 12.0. Sem número → None."""
    t = (text or "").strip().upper().replace("R$", "").replace("\u2212", "-").replace("\xa0", "").replace(" ", "")
    if not t:
        return None
    sign = 1
    if t.startswith("(") and t.endswith(")"):
        sign, t = -1, t[1:-1]
    if t.endswith("D") or t.endswith("-"):
        sign, t = -sign, t[:-1]
    elif t.endswith("C") or t.endswith("+"):
        t = t[:-1]
    if t.startswith("-"):
        sign, t = -sign, t[1:]
    elif t.startswith("+"):
        t = t[1:]
    if not _NUM.match(t):
        return None
    if decimal is None:  # o último separador é o decimal, se tiver até 2 casas depois dele
        last = max(t.rfind(","), t.rfind("."))
        decimal = t[last] if last >= 0 and len(t) - last - 1 <= 2 else ("," if "." in t else ".")
    thousands = "." if decimal == "," else ","
    t = t.replace(thousands, "").replace(decimal, ".")
    try:
        return sign * round(float(t), 2)
    except ValueError:
        return None


def _is_number(text: str) -> bool:
    return parse_number(text) is not None and bool(re.search(r"\d", text or ""))


_BALANCE_LINE = re.compile(r"^(SALDO|SDO|TOTAL|S\.?A\.?L\.?D\.?O)")


def is_balance_line(description: str) -> bool:
    return bool(_BALANCE_LINE.match(normalize_description(description).replace(" ", "")))


# ---------------------------------------------------------------- formato
def _rows(text: str, delimiter: str) -> list[list[str]]:
    rows = []
    for r in csv.reader(io.StringIO(text), delimiter=delimiter):
        cells = [c.strip() for c in r]
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            rows.append(cells)
    return rows


def _looks_like_data(row: list[str]) -> bool:
    return any(_date_parts(c) for c in row) and sum(1 for c in row if _is_number(c) and not _date_parts(c)) >= 1


def _pick_delimiter(text: str) -> tuple[str, list[list[str]]]:
    best = None
    sample = "\n".join(text.splitlines()[:SAMPLE])
    for i, d in enumerate(DELIMITERS):
        rows = _rows(sample, d)
        good = sum(1 for r in rows if len(r) > 1 and _looks_like_data(r))
        widths = Counter(len(r) for r in rows if len(r) > 1)
        score = (good, widths.most_common(1)[0][1] if widths else 0, -i)
        if best is None or score > best[0]:
            best = (score, d)
    if best is None or best[0][0] == 0:
        raise CSVError("Não achei lançamentos no arquivo (cada linha precisa de uma data e um valor)")
    d = best[1]
    return d, _rows(text, d)


_NAMES = {
    "date": ("data", "date", "dt", "dia"),
    "description": ("descricao", "historico", "lancamento", "title", "titulo", "description", "estabelecimento", "memo",
                    "detalhe", "detalhes", "complemento", "favorecido", "beneficiario", "nome", "transacao", "movimentacao",
                    "identificacao", "observacao"),
    "amount": ("valor", "amount", "value", "quantia", "montante", "valor rs", "valor r"),
    "credit": ("credito", "creditos", "entrada", "entradas", "credit", "credits"),
    "debit": ("debito", "debitos", "saida", "saidas", "debit", "debits"),
    "type": ("tipo", "natureza", "d c", "dc", "c d", "cd", "operacao", "sinal"),
    "balance": ("saldo", "balance", "saldo rs"),
    "ignore": ("identificador", "id", "categoria", "category", "parcela", "documento", "doc", "agencia", "ag origem",
               "origem", "conta", "cartao", "final do cartao", "moeda", "cotacao"),
}


def _header_role(name: str) -> str | None:
    n = re.sub(r"[^a-z0-9 ]", " ", _norm(name))
    n = re.sub(r"\s+", " ", n).strip()
    words = n.split()
    if not n:
        return None
    if n in _NAMES["ignore"]:
        return None
    if any(w.startswith("saldo") or w == "balance" for w in words):
        return "balance"
    if words[0] in ("data", "date", "dt") or n in _NAMES["date"]:
        return "date" if "venc" not in n else None
    if n in _NAMES["type"]:
        return "type"
    if any(w in _NAMES["credit"] for w in words):
        return "credit"
    if any(w in _NAMES["debit"] for w in words):
        return "debit"
    if any(w in ("valor", "amount", "value", "quantia", "montante") for w in words):
        return "amount"
    if any(w in _NAMES["description"] for w in words):
        return "description"
    return None


_TYPE_VALUES = {"D": -1, "C": 1, "DEBITO": -1, "CREDITO": 1, "SAIDA": -1, "ENTRADA": 1, "DEBIT": -1, "CREDIT": 1, "-": -1, "+": 1}


def _type_sign(text: str) -> int | None:
    return _TYPE_VALUES.get(normalize_description(text).replace(" ", ""))


def _share(rows: list[list[str]], col: int, test) -> float:
    vals = [r[col] for r in rows if col < len(r) and r[col]]
    return sum(1 for v in vals if test(v)) / len(vals) if vals else 0.0


def detect_columns(headers: list[str], has_header: bool, data: list[list[str]], width: int) -> Columns:
    cols = Columns()
    is_date = lambda v: _date_parts(v) is not None  # noqa: E731
    is_num = lambda v: _is_number(v) and not _date_parts(v)  # noqa: E731
    if has_header:
        for i, h in enumerate(headers):
            role = _header_role(h)
            if role == "date" and cols.date is None and _share(data, i, is_date) >= 0.6:
                cols.date = i
            elif role == "description":
                cols.description.append(i)
            elif role in ("amount", "credit", "debit", "balance") and getattr(cols, role) is None and _share(data, i, is_num) >= 0.3:
                setattr(cols, role, i)
            elif role == "type" and cols.type is None and _share(data, i, lambda v: _type_sign(v) is not None) >= 0.6:
                cols.type = i
        if cols.amount is not None:
            cols.credit = cols.debit = None
        elif (cols.credit is None) != (cols.debit is None):  # só uma das duas: é o valor
            cols.amount, cols.credit, cols.debit = cols.credit if cols.credit is not None else cols.debit, None, None
    used = {c for c in (cols.date, cols.amount, cols.credit, cols.debit, cols.type, cols.balance) if c is not None}
    if cols.date is None:
        cols.date = next((i for i in range(width) if i not in used and _share(data, i, is_date) >= 0.8), None)
        used.add(cols.date)
    if cols.amount is None and cols.credit is None:
        nums = [i for i in range(width) if i not in used and _share(data, i, is_num) >= 0.8]
        # sem nome: o valor costuma ser a coluna que tem negativos; a outra é o saldo
        signed = [i for i in nums if any((parse_number(r[i]) or 0) < 0 for r in data if i < len(r))]
        if nums:
            cols.amount = (signed or nums)[0]
            used.add(cols.amount)
            rest = [i for i in nums if i != cols.amount]
            if rest and cols.balance is None and not has_header:
                cols.balance = rest[-1]
                used.add(cols.balance)
    if not cols.description:
        texts = [i for i in range(width) if i not in used and _share(data, i, lambda v: not is_num(v) and not is_date(v)) >= 0.6]
        if texts:
            longest = max(texts, key=lambda i: sum(len(r[i]) for r in data if i < len(r)))
            cols.description = [longest]
    return cols


# ---------------------------------------------------------------- leitura
def parse_csv(content: bytes, columns: Columns | None = None) -> CSVStatement:
    """Lê o arquivo. `columns` força o papel das colunas (correção feita na tela); sem ele, descobre sozinho."""
    if not content or not content.strip():
        raise CSVError("Arquivo vazio")
    text = decode(content)
    if "<OFX>" in text[:2000].upper():
        raise CSVError("Este arquivo é um OFX: envie como OFX")
    delimiter, rows = _pick_delimiter(text)
    first = next(i for i, r in enumerate(rows) if len(r) > 1 and _looks_like_data(r))
    prev = rows[first - 1] if first > 0 else None
    has_header = bool(prev and len(prev) > 1 and not any(_date_parts(c) for c in prev)
                      and sum(1 for c in prev if c and not _is_number(c)) >= 2)
    body = rows[first:]
    width = max(max(len(r) for r in body if _looks_like_data(r)), len(prev) if has_header else 0)
    headers = [(prev[i] if has_header and i < len(prev) and prev[i] else f"Coluna {i + 1}") for i in range(width)]
    data = [r + [""] * (width - len(r)) for r in body if len(r) > 1]
    cols = columns or detect_columns(headers, has_header, data[:SAMPLE], width)
    _check(cols, width)

    money_cols = [c for c in (cols.amount, cols.credit, cols.debit, cols.balance) if c is not None]
    cells = [r[c] for r in data for c in money_cols if c < len(r) and r[c]]
    comma = sum(1 for v in cells if re.search(r"\d,\d{1,2}(?:\s*[DC])?\s*\)?$", v.strip(), re.IGNORECASE))
    dot = sum(1 for v in cells if re.search(r"\d\.\d{1,2}(?:\s*[DC])?\s*\)?$", v.strip(), re.IGNORECASE))
    decimal = "," if comma >= dot else "."
    parts = [_date_parts(r[cols.date]) for r in data if cols.date < len(r)]
    parts = [p for p in parts if p and not p[3]]
    month_first = bool(parts) and any(p[1] > 12 for p in parts) and not any(p[0] > 12 for p in parts)

    st = CSVStatement(delimiter=delimiter, headers=headers, has_header=has_header, columns=cols, decimal=decimal)
    seen: dict[tuple, int] = {}
    balances: list[tuple[date, int, float]] = []
    parsed: list[tuple[int, CSVRow]] = []
    for line, r in enumerate(data):
        d = parse_date(r[cols.date], month_first)
        desc = " - ".join(dict.fromkeys(r[i] for i in cols.description if i < len(r) and r[i])) or ""
        if cols.amount is not None:
            value = parse_number(r[cols.amount], decimal)
        else:
            cr, db = parse_number(r[cols.credit], decimal), parse_number(r[cols.debit], decimal)
            value = None if cr is None and db is None else abs(cr or 0) - abs(db or 0)
        if value is not None and cols.type is not None:
            sign = _type_sign(r[cols.type])
            value = abs(value) * sign if sign else value
        bal = parse_number(r[cols.balance], decimal) if cols.balance is not None else None
        if d is None:
            st.skipped += 1
            continue
        if is_balance_line(desc):  # "SALDO ANTERIOR", "SALDO DO DIA": não é lançamento, mas diz o saldo
            v = bal if bal is not None else value
            if v is not None:
                balances.append((d, line, v))
            st.skipped += 1
            continue
        if value is None or value == 0:
            st.skipped += 1
            continue
        if bal is not None:
            balances.append((d, line, bal))
        parsed.append((line, CSVRow(date=d, amount=round(value, 2), description=(desc or "Lançamento")[:255])))

    if not parsed:
        raise CSVError("Nenhum lançamento reconhecido: confira as colunas de data e valor")
    # arquivo do mais novo para o mais antigo: a ordem dentro do mesmo dia também é invertida
    descending = parsed[0][1].date > parsed[-1][1].date
    for _line, row in parsed:
        base = (row.date.isoformat(), f"{row.amount:.2f}", normalize_description(row.description))
        seen[base] = seen.get(base, 0) + 1
        row.dedupe_key = hashlib.sha1("|".join((*base, str(seen[base]))).encode()).hexdigest()[:40]
        st.transactions.append(row)
    if balances:
        d, _, v = max(balances, key=lambda b: (b[0], -b[1] if descending else b[1]))
        st.balance, st.balance_date = v, d
    return st


def _check(cols: Columns, width: int) -> None:
    idx = [cols.date, cols.amount, cols.credit, cols.debit, cols.type, cols.balance, *cols.description]
    if any(i is not None and not 0 <= i < width for i in idx):
        raise CSVError("Coluna fora do arquivo")
    if cols.date is None:
        raise CSVError("Escolha a coluna da data")
    if cols.amount is None and (cols.credit is None or cols.debit is None):
        raise CSVError("Escolha a coluna do valor (ou as de entrada e de saída)")


def columns_from(data: dict | None) -> Columns | None:
    """Colunas vindas da tela (JSON). Campos ausentes ficam vazios."""
    if not data:
        return None
    try:
        desc = data.get("description") or []
        return Columns(date=_opt(data.get("date")), description=[int(i) for i in (desc if isinstance(desc, list) else [desc])],
                       amount=_opt(data.get("amount")), credit=_opt(data.get("credit")), debit=_opt(data.get("debit")),
                       type=_opt(data.get("type")), balance=_opt(data.get("balance")))
    except (TypeError, ValueError) as exc:
        raise CSVError("Colunas inválidas") from exc


def _opt(v) -> int | None:
    return None if v is None or v == "" else int(v)
