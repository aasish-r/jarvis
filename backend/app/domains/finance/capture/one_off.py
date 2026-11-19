"""Capture's proposal that an Expense is One-off (#515). Pure rules, no database.

A One-off is a flag the owner can always flip. Capture proposes it once, when it
creates the row: a one-time kind of purchase (tax, jewellery, a fee, a down payment)
or an amount far above the Head's recent norm. The model's hint only speaks when the
threshold cannot judge.
"""

from __future__ import annotations

import re
import statistics

ONE_OFF_MULTIPLE = 3
ONE_OFF_FLOOR_MINOR = 500_000  # Rs.5,000
ONE_OFF_HISTORY_MONTHS = 6
ONE_OFF_MIN_MONTHS = 3

_ONE_TIME_RE = re.compile(
    r"\b(?:income|advance)\s+tax\b"
    r"|\bself[\s-]?assessment\s+tax\b"
    r"|\bjewel(?:le)?ry\b|\bjewell?ers?\b"
    r"|\btuition\b"
    r"|\b(?:college|school|university|semester|admission)\s+fees?\b"
    r"|\bdown[\s-]?payment\b",
    re.IGNORECASE,
)


def reads_one_time_kind(*texts: str | None) -> bool:
    """Any text names a one-time kind of purchase."""
    return any(_ONE_TIME_RE.search(text) for text in texts if text)


def outlier(amount_minor: int, monthly_totals: list[int]) -> bool | None:
    """Is ``amount_minor`` far above the Head's norm? ``None``: too little history.

    ``monthly_totals`` are the Head's net My share for each recent complete month;
    months with no spend (<= 0) are ignored.
    """
    spent = [total for total in monthly_totals if total > 0]
    if len(spent) < ONE_OFF_MIN_MONTHS:
        return None
    median = statistics.median(spent)
    return amount_minor >= ONE_OFF_MULTIPLE * median and amount_minor >= ONE_OFF_FLOOR_MINOR


def propose_one_off(*, kind_hit: bool, outlier: bool | None, llm_hint: bool | None) -> bool:
    """Kind word wins; else the deterministic threshold; else the model's hint."""
    if kind_hit:
        return True
    if outlier is not None:
        return outlier
    return llm_hint is True
