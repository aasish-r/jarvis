"""Money conversion and display helpers (paise ⇄ rupees, Indian grouping)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.domains.finance.models import DEFAULT_CURRENCY

CURRENCY_SYMBOLS = {DEFAULT_CURRENCY: "₹"}


def rupees_to_minor(value: float | int | str) -> int:
    """Convert a rupee amount (as a model or API caller states it) to paise.

    Money is stored as integer minor units; this is the one conversion point, so
    a tool call saying "₹2,400.50" (or "2,400.50") never becomes a float in the
    ledger. Grouping separators, the rupee symbol and surrounding whitespace are
    tolerated; anything else is a ``decimal.InvalidOperation``.
    """
    cleaned = str(value).replace(",", "").replace("₹", "").strip()
    quantized = Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(quantized * 100)


def _indian_group(digits: str) -> str:
    """Group a digit string the Indian way: last 3, then pairs (1,29,561)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join([*parts, tail])


def format_inr(minor: int, *, force_decimals: bool = False) -> str:
    """A human amount for Assistant prose: ``₹1,29,561`` / ``-₹2,400`` / ``₹99.50``."""
    sign = "-" if minor < 0 else ""
    absolute = abs(minor)
    rupees, paise = divmod(absolute, 100)
    grouped = _indian_group(str(rupees))
    if paise or force_decimals:
        return f"{sign}{CURRENCY_SYMBOLS[DEFAULT_CURRENCY]}{grouped}.{paise:02d}"
    return f"{sign}{CURRENCY_SYMBOLS[DEFAULT_CURRENCY]}{grouped}"
