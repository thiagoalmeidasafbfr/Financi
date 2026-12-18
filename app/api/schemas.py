"""Formato das entradas da API (o que cada tela envia). As regras de negócio ficam nos serviços."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(ge=Decimal("-999999999"), le=Decimal("999999999"))]
Positive = Annotated[Decimal, Field(gt=0, le=Decimal("999999999"))]
Text = Annotated[str, Field(max_length=255)]
LongText = Annotated[str, Field(max_length=2000)]


class In(BaseModel):
    model_config = ConfigDict(extra="ignore")

    def data(self) -> dict:
        """Só o que foi enviado (para editar sem apagar o que não veio)."""
        return self.model_dump(exclude_unset=True)


class PersonIn(In):
    name: Annotated[str, Field(min_length=1, max_length=80)]


class AccountIn(In):
    name: Text | None = None
    kind: Literal["corrente", "poupanca", "dinheiro", "investimento", "cartao"] | None = None
    institution: Text | None = None
    owner_id: int | None = None
    opening_balance: Money | None = None
    closing_day: int | None = None
    due_day: int | None = None
    credit_limit: Money | None = None
    payment_account_id: int | None = None
    active: bool | None = None


class CategoryIn(In):
    name: Annotated[str, Field(max_length=80)] | None = None
    kind: Literal["despesa", "receita"] | None = None
    parent_id: int | None = None
    active: bool | None = None
    sort_order: int | None = None


class RepeatIn(In):
    frequency: Literal["mensal", "semanal", "anual"] = "mensal"
    count: Annotated[int, Field(ge=1, le=480)] | None = None
    until: dt.date | None = None


class TransactionIn(In):
    kind: Literal["despesa", "receita", "transferencia"]
    account_id: int
    to_account_id: int | None = None
    amount: Positive
    description: Text | None = None
    date: dt.date | None = None
    due_date: dt.date | None = None
    paid: bool | None = None
    paid_at: dt.date | None = None
    category_id: int | None = None
    notes: LongText | None = None
    repeat: RepeatIn | None = None
    installments: Annotated[int, Field(ge=2, le=480)] | None = None
    invoice_id: int | None = None


class TransactionPatch(In):
    kind: Literal["despesa", "receita", "transferencia"] | None = None
    account_id: int | None = None
    to_account_id: int | None = None
    amount: Positive | None = None
    description: Text | None = None
    date: dt.date | None = None
    due_date: dt.date | None = None
    paid: bool | None = None
    paid_at: dt.date | None = None
    category_id: int | None = None
    notes: LongText | None = None
    invoice_id: int | None = None


class PayIn(In):
    paid_at: dt.date | None = None
    amount: Positive | None = None


class BulkIds(In):
    ids: Annotated[list[int], Field(min_length=1, max_length=2000)]


class ResetIn(In):
    confirmation: Annotated[str, Field(max_length=20)]


class ChatMessage(In):
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(max_length=4000)]


class ChatIn(In):
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=60)]
    person: str | None = None


class ProfileIn(In):
    name: Annotated[str, Field(max_length=40)] | None = None
    avisos: dict[str, bool] | None = None
    ocultar_primeiros_passos: bool | None = None


class BulkCategory(In):
    ids: Annotated[list[int], Field(min_length=1, max_length=2000)]
    category_id: int | None = None


class InvoicePay(In):
    account_id: int
    amount: Positive | None = None
    date: dt.date | None = None
    paid: bool = True


class SeriesPatch(In):
    description: Text | None = None
    amount: Positive | None = None
    category_id: int | None = None
    account_id: int | None = None
    notes: LongText | None = None


class SeriesEnd(In):
    from_date: dt.date


GridSection = Literal["entradas", "fixas", "parcelas", "agendadas", "dia_a_dia"]
RowKey = Annotated[str, Field(min_length=1, max_length=300)]


class GridGroupIn(In):
    name: Annotated[str, Field(max_length=120)] | None = None
    section: GridSection | None = None
    flow: Literal["entrada", "saida"] | None = None
    keys: Annotated[list[RowKey], Field(max_length=500)] | None = None


class GridPlaceIn(In):
    key: RowKey
    section: GridSection | None = None
    group_id: int | None = None


class LoanIn(In):
    name: Text | None = None
    loan_kind: Literal["emprestimo", "consignado", "financiamento", "cheque_especial", "acordo", "outro"] | None = None
    creditor: Text | None = None
    installment: Positive | None = None
    monthly_rate: Annotated[float, Field(ge=0, le=30)] | None = None
    first_due: dt.date | None = None
    total: Annotated[int, Field(ge=1, le=480)] | None = None
    paid_count: Annotated[int, Field(ge=0, le=480)] | None = None
    balance: Positive | None = None
    principal: Positive | None = None
    contracted_on: dt.date | None = None
    account_id: int | None = None
    category_id: int | None = None
    notes: LongText | None = None


class PayoffIn(In):
    date: dt.date
    amount: Positive | None = None
    account_id: int | None = None
    paid: bool = False


class BudgetIn(In):
    category_id: int
    amount: Money | None = None
    month: dt.date | None = None


class GoalIn(In):
    name: Text | None = None
    target: Positive | None = None
    target_date: dt.date | None = None
    account_id: int | None = None
    notes: LongText | None = None
    active: bool | None = None


class ContributionIn(In):
    date: dt.date | None = None
    amount: Money
    notes: Text | None = None


class RuleIn(In):
    pattern: Annotated[str, Field(max_length=120)]
    match: Literal["exact", "contains"] = "contains"
    category_id: int | None = None
    transfer: bool = False
