"""Modelo de dados: um único livro-caixa.

  Person ── Account ── Transaction ── Category (subcategoria: parent)
              │            ├─ Invoice   (cartão: a fatura em que a compra cai)
              │            ├─ Series    (recorrência, parcelamento ou empréstimo que gerou o lançamento)
              │            ├─ transfer_id (os dois lados de uma transferência)
              │            └─ ImportBatch (extrato OFX ou planilha de onde veio)
              └─ (cartão: limite, dia de fechamento e de vencimento, conta de pagamento)
  Loan      dados do empréstimo (juros, credor) de uma Series do tipo empréstimo
  Budget    limite por categoria (todo mês ou de um mês)
  Goal      meta: valor-alvo; progresso pelo saldo de uma conta ou pelos aportes (GoalContribution)
  Rule      estabelecimento → categoria (ou transferência), aprendida com as correções
  GridGroup grupo do Mês a mês criado pela pessoa (seção nova ou subgrupo de uma seção) e GridPlacement, onde
            cada linha movida fica
  Passkey   Face ID / digital de cada aparelho
  Meta      informações internas (relatório da migração)

Convenções: valores em Decimal; `amount` do lançamento tem sinal (negativo = saída da conta, positivo = entrada).
`paid_at` preenchido = efetivado (pago/recebido). No cartão, a compra é efetivada na data (e as parcelas futuras
desde a compra: já ocupam o limite); só recorrências futuras ficam pendentes até a data chegar.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Money = Numeric(14, 2)

ACCOUNT_KINDS = ("corrente", "poupanca", "dinheiro", "investimento", "cartao")
LIQUID_KINDS = ("corrente", "poupanca", "dinheiro")
TX_KINDS = ("despesa", "receita", "transferencia")
CATEGORY_KINDS = ("despesa", "receita")
SERIES_KINDS = ("recorrente", "parcelado", "emprestimo")
FREQUENCIES = ("mensal", "semanal", "anual")
LOAN_KINDS = ("emprestimo", "consignado", "financiamento", "cheque_especial", "acordo", "outro")
GRID_SECTIONS = ("entradas", "fixas", "parcelas", "agendadas", "dia_a_dia")
GRID_FLOWS = ("entrada", "saida")


class Person(Base):
    __tablename__ = "fin_people"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class Account(Base):
    __tablename__ = "fin_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    institution: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="corrente")
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("fin_people.id", ondelete="SET NULL"))  # vazio = conjunta
    bank_id: Mapped[str | None] = mapped_column(String(40))  # identificação no OFX
    acct_id: Mapped[str | None] = mapped_column(String(60), index=True)
    opening_balance: Mapped[Decimal] = mapped_column(Money, default=0)
    closing_day: Mapped[int | None] = mapped_column(Integer)  # cartão
    due_day: Mapped[int | None] = mapped_column(Integer)
    credit_limit: Mapped[Decimal | None] = mapped_column(Money)
    payment_account_id: Mapped[int | None] = mapped_column(ForeignKey("fin_accounts.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    owner: Mapped[Person | None] = relationship()

    @property
    def is_card(self) -> bool:
        return self.kind == "cartao"


class Category(Base):
    __tablename__ = "fin_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="despesa")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="SET NULL"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    parent: Mapped["Category | None"] = relationship(remote_side=[id])


class ImportBatch(Base):
    __tablename__ = "fin_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), default="ofx")  # ofx | planilha
    account_id: Mapped[int | None] = mapped_column(ForeignKey("fin_accounts.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    total: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    by_rule: Mapped[int] = mapped_column(Integer, default=0)
    by_ai: Mapped[int] = mapped_column(Integer, default=0)
    uncategorized: Mapped[int] = mapped_column(Integer, default=0)
    balance: Mapped[Decimal | None] = mapped_column(Money)  # saldo informado pelo banco
    balance_date: Mapped[date | None] = mapped_column(Date)
    matched: Mapped[str | None] = mapped_column(Text)  # JSON: como estavam os lançamentos conciliados (para desfazer)


class Invoice(Base):
    """Fatura de cartão. `month` é o mês do fechamento; a situação (aberta, fechada, paga) é calculada."""

    __tablename__ = "fin_invoices"
    __table_args__ = (UniqueConstraint("account_id", "month", name="uq_invoice_month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("fin_accounts.id", ondelete="CASCADE"), index=True)
    month: Mapped[date] = mapped_column(Date)
    closing_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)


class Series(Base):
    """Modelo que gera lançamentos: recorrência (todo mês/semana/ano), parcelamento ou empréstimo."""

    __tablename__ = "fin_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), default="recorrente")
    tx_kind: Mapped[str] = mapped_column(String(15), default="despesa")
    account_id: Mapped[int] = mapped_column(ForeignKey("fin_accounts.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(String(255))
    amount: Mapped[Decimal] = mapped_column(Money)  # positivo, por ocorrência
    frequency: Mapped[str] = mapped_column(String(10), default="mensal")
    day: Mapped[int | None] = mapped_column(Integer)  # dia do mês (31 = último dia)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)  # vazio = sem fim
    count: Mapped[int | None] = mapped_column(Integer)  # nº de parcelas
    generated_until: Mapped[date | None] = mapped_column(Date)  # última ocorrência já criada (data original)
    notes: Mapped[str | None] = mapped_column(Text)
    import_id: Mapped[int | None] = mapped_column(ForeignKey("fin_imports.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship()
    loan: Mapped["Loan | None"] = relationship(back_populates="series", uselist=False, cascade="all, delete-orphan")


class Loan(Base):
    __tablename__ = "fin_loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("fin_series.id", ondelete="CASCADE"), unique=True)
    loan_kind: Mapped[str] = mapped_column(String(20), default="emprestimo")
    creditor: Mapped[str | None] = mapped_column(String(120))
    monthly_rate: Mapped[float | None] = mapped_column(Float)  # 0.0189 = 1,89% a.m.
    informed_balance: Mapped[Decimal | None] = mapped_column(Money)  # saldo devedor informado (acordo sem prazo)
    principal: Mapped[Decimal | None] = mapped_column(Money)  # valor que caiu na conta (para o custo efetivo)
    contracted_on: Mapped[date | None] = mapped_column(Date)  # quando o dinheiro caiu
    notes: Mapped[str | None] = mapped_column(Text)

    series: Mapped[Series] = relationship(back_populates="loan")


class Transaction(Base):
    __tablename__ = "fin_transactions"
    __table_args__ = (UniqueConstraint("account_id", "dedupe_key", name="uq_tx_dedupe"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(15), default="despesa")
    account_id: Mapped[int] = mapped_column(ForeignKey("fin_accounts.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)  # competência (data da compra/do lançamento)
    due_date: Mapped[date | None] = mapped_column(Date)  # vencimento (vazio = a própria data)
    paid_at: Mapped[date | None] = mapped_column(Date)  # efetivado em (vazio = pendente)
    amount: Mapped[Decimal] = mapped_column(Money)
    description: Mapped[str] = mapped_column(String(255))
    merchant: Mapped[str] = mapped_column(String(120), index=True)  # chave normalizada para as regras
    category_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="SET NULL"))
    categorized_by: Mapped[str | None] = mapped_column(String(10))  # regra | padrao | ia | manual
    confidence: Mapped[float | None] = mapped_column(Float)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    transfer_id: Mapped[str | None] = mapped_column(String(36), index=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("fin_invoices.id", ondelete="SET NULL"), index=True)
    series_id: Mapped[int | None] = mapped_column(ForeignKey("fin_series.id", ondelete="SET NULL"), index=True)
    installment_n: Mapped[int | None] = mapped_column(Integer)
    installment_total: Mapped[int | None] = mapped_column(Integer)
    dedupe_key: Mapped[str] = mapped_column(String(120))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("fin_imports.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship()
    category: Mapped[Category | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship()
    series: Mapped[Series | None] = relationship()

    @property
    def paid(self) -> bool:
        return self.paid_at is not None

    @property
    def when_due(self) -> date:
        return self.due_date or self.date


class Rule(Base):
    """Estabelecimento → categoria ou transferência. `exact` compara a chave inteira; `contains` procura o trecho."""

    __tablename__ = "fin_rules"
    __table_args__ = (UniqueConstraint("pattern", "match", name="uq_rule_pattern"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    pattern: Mapped[str] = mapped_column(String(120))
    match: Mapped[str] = mapped_column(String(10), default="exact")
    category_id: Mapped[int | None] = mapped_column(ForeignKey("fin_categories.id", ondelete="CASCADE"))
    transfer: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(12), default="aprendida")  # aprendida | manual | padrao | ia
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Budget(Base):
    """Limite mensal de uma categoria. month vazio = vale para todo mês."""

    __tablename__ = "fin_budgets"
    __table_args__ = (UniqueConstraint("category_id", "month", name="uq_budget"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("fin_categories.id", ondelete="CASCADE"))
    month: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)


class Goal(Base):
    __tablename__ = "fin_goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    target: Mapped[Decimal] = mapped_column(Money)
    target_date: Mapped[date | None] = mapped_column(Date)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("fin_accounts.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    contributions: Mapped[list["GoalContribution"]] = relationship(cascade="all, delete-orphan",
                                                                   order_by="GoalContribution.date")


class GoalContribution(Base):
    __tablename__ = "fin_goal_contributions"

    id: Mapped[int] = mapped_column(primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("fin_goals.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)  # negativo = retirada
    notes: Mapped[str | None] = mapped_column(String(255))


class GridGroup(Base):
    """Grupo do Mês a mês: uma seção nova da tabela (section vazio) ou um subgrupo dentro de uma das seções
    (Contas fixas, Parcelas e empréstimos…). flow diz se soma nas entradas ou nas saídas."""
    __tablename__ = "fin_grid_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    section: Mapped[str | None] = mapped_column(String(20))
    flow: Mapped[str] = mapped_column(String(10), default="saida")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class GridPlacement(Base):
    """Onde fica uma linha do Mês a mês que a pessoa mudou de lugar: numa das seções ou num grupo.
    row_key é a chave da linha na tabela (s12 = recorrência 12, a:despesa:iptu = agendados, c5 = categoria 5)."""
    __tablename__ = "fin_grid_placements"

    row_key: Mapped[str] = mapped_column(String(300), primary_key=True)
    section: Mapped[str | None] = mapped_column(String(20))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("fin_grid_groups.id", ondelete="CASCADE"), index=True)


@event.listens_for(Series, "after_delete")
def _forget_grid_place(mapper, connection, target) -> None:
    """A recorrência apagada sai também do grupo do Mês a mês (no SQLite o id pode voltar numa série nova)."""
    connection.execute(GridPlacement.__table__.delete().where(GridPlacement.row_key == f"s{target.id}"))


class Passkey(Base):
    """Credencial WebAuthn (passkey) de um aparelho: a chave pública que confere o Face ID / digital."""

    __tablename__ = "fin_passkeys"

    id: Mapped[int] = mapped_column(primary_key=True)
    credential_id: Mapped[str] = mapped_column(String(512), unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)


class Meta(Base):
    __tablename__ = "fin_meta"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
