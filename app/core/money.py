"""Dinheiro sempre como Decimal com 2 casas (nada de ponto flutuante nas somas)."""
from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def D(value) -> Decimal:
    """Converte qualquer valor (Decimal, int, float, str, None) para Decimal com 2 casas."""
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, float):
        d = Decimal(repr(value))  # repr dá a forma mais curta: 0.1 → "0.1", não 0.1000000000000000055…
    else:
        d = Decimal(str(value))
    return d.quantize(CENT, ROUND_HALF_UP)


def split(total: Decimal, n: int) -> list[Decimal]:
    """Divide em n partes iguais; os centavos que sobram vão para a última (100 em 3 = 33,33 + 33,33 + 33,34)."""
    if n < 1:
        raise ValueError("número de partes inválido")
    total = D(total)
    base = (total / n).quantize(CENT, ROUND_DOWN)
    return [base] * (n - 1) + [total - base * (n - 1)]
