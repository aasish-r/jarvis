"""Rupee amounts as written in email, read in integer paise (#354).

This is half of the trust boundary: the model *proposes* an amount string, and
code proves it from the evidence. :func:`parse_amount_minor` reads one amount
under tolerant Indian formatting (``Rs.1,23,456.50``, ``Rs 500``, ``INR 1234.5``,
``₹ 2,000``, ``1,99,473.16``, ``Rs.500/-``); :func:`amount_in_body` says whether
the email body states that same paise value as a money figure. Values are
compared as integers via :class:`~decimal.Decimal`; no float ever enters.

A body token counts as a money figure when a currency marker sits next to it
(``Rs``/``INR``/``₹`` before, ``INR``/``/-``/``rupees`` after) or when it is
written like money (comma-grouped or with paise). A bare integer such as the
``5000`` in "card ending 5000" or a reference number is never proof.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_CURRENCY = r"(?:rs\.?|inr|₹)"
# A grouped number (Indian 1,23,456 or Western 1,234,567) or a plain digit run,
# then up to two decimals. Lookarounds keep a match from starting or ending
# inside a longer number ("5,000" inside "15,000.00").
_NUMBER = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?"
_START = r"(?<!\d)(?<!\d,)(?<!\d\.)"
_END = r"(?!\d)(?!,\d)(?!\.\d)"

_ONE_AMOUNT_RE = re.compile(
    rf"^\s*(?:{_CURRENCY}\s*[:.]?\s*)?(?P<num>{_NUMBER})\s*(?:/-)?\s*(?:{_CURRENCY}|rupees)?\s*$",
    re.IGNORECASE,
)
_BODY_TOKEN_RE = re.compile(
    rf"(?P<pre>{_CURRENCY}\s*[:.]?\s*)?{_START}(?P<num>{_NUMBER}){_END}"
    rf"(?P<post>\s*(?:/-|inr\b|rupees\b))?",
    re.IGNORECASE,
)
_GROUPING_RE = re.compile(r"^\d{1,3}(?:,\d{2,3})+$|^\d+$")


def _to_minor(number: str) -> int | None:
    integer, _, fraction = number.partition(".")
    if not _GROUPING_RE.match(integer):
        return None
    try:
        value = Decimal(integer.replace(",", "") + ("." + fraction if fraction else ""))
    except InvalidOperation:
        return None
    return int(value * 100)


def parse_amount_minor(text: str | None) -> int | None:
    """One amount string → paise, or ``None`` when it is not exactly one amount."""
    if not text:
        return None
    match = _ONE_AMOUNT_RE.match(text)
    if match is None:
        return None
    return _to_minor(match.group("num"))


def _looks_monetary(number: str) -> bool:
    return "," in number or "." in number


def body_amounts(body: str) -> list[int]:
    """Every money figure the body states, in paise (see the module docstring)."""
    values: list[int] = []
    for match in _BODY_TOKEN_RE.finditer(body or ""):
        number = match.group("num")
        marked = bool(match.group("pre")) or bool(match.group("post"))
        if not marked and not _looks_monetary(number):
            continue
        value = _to_minor(number)
        if value is not None:
            values.append(value)
    return values


def amount_in_body(amount: str | None, body: str) -> bool:
    """True when ``amount`` parses and the body states the same paise value."""
    value = parse_amount_minor(amount)
    if value is None or value <= 0:
        return False
    return value in body_amounts(body)
