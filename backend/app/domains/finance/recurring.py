"""The one recurring detector for Money: a payee that charges on a cadence.

Pure: no database and no clock. Callers load posted spending rows, reduce each to a
``Charge`` and pass the user-local ``as_of`` in; nothing here calls ``date.today()``.

"Recurring" is *derived* from a payee's history (grouped by the payee match key,
``normalize.payee_match_key``); nothing is stored on a transaction and the owner
never marks it by hand. Consumers are the trends Recurring / Everyday / One-off
split (#517) and suggested Bills (#519).

Medians are integers: the middle value for an odd count, the floor of the mean of
the two middle values for an even count (so ₹499 and ₹649 give ₹574).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.domains.finance import windows

Cadence = Literal["monthly", "yearly", "likely_yearly"]

# Two amounts are "similar" when they differ from the reference by at most
# ``TOLERANCE`` of it, or ``TOLERANCE_FLOOR_MINOR`` when that is larger. 25% lets
# usage-priced bills (cloud, phone, electricity) and a small price change stay in
# band; the ₹20 floor keeps tiny charges (a ₹30 cloud bill that swings by a few
# rupees) from being rejected by a percentage of almost nothing.
TOLERANCE = 0.25
TOLERANCE_FLOOR_MINOR = 2_000
# Monthly looks at the last ``MONTHLY_WINDOW`` calendar months, the current month
# included (a subscription that stopped drops out as soon as its months age out),
# and needs ``MONTHLY_MIN`` of them in band.
MONTHLY_WINDOW = 4
MONTHLY_MIN = 3
# A month with more charges than this is disqualified: frequent payees (food
# delivery, cabs) are everyday spending, not a subscription.
MAX_CHARGES_PER_MONTH = 2
# Yearly: the last two charges are 335..395 days apart, and the latest is no older
# than ``YEAR_MAX_DAYS`` (a lapsed yearly drops out).
YEAR_MIN_DAYS = 335
YEAR_MAX_DAYS = 395
# How much history a caller needs to load for the detector to see everything it uses.
HISTORY_MONTHS = 25

_ANNUAL_WORDING = re.compile(
    r"\b(?:annual fee|annual plan|annual subscription|annual membership|membership|"
    r"renewal|yearly plan|yearly subscription)s?\b",
    re.IGNORECASE,
)
_GROUP_ORDER = {"monthly": 0, "yearly": 1, "likely_yearly": 2}


@dataclass(frozen=True)
class Charge:
    """One posted Expense or refund row, already reduced to its payee."""

    match_key: str  # normalize.payee_match_key of counterparty, else merchant
    label: str  # the human payee name of that row
    occurred_on: date
    direction: str  # "expense" | "refund"
    my_share_minor: int  # >= 0, paise
    head_id: str | None
    wording: str  # title, merchant, counterparty, note and the Head's name, joined


@dataclass(frozen=True)
class RecurringPayee:
    match_key: str
    label: str  # label of the latest charge
    cadence: Cadence
    typical_minor: int
    last_charged_on: date
    last_minor: int
    next_expected_on: date  # one cycle after the last charge; may be before as_of
    head_id: str | None  # Head of the latest charge

    @property
    def is_recurring(self) -> bool:
        return self.cadence != "likely_yearly"


def _median(values: list[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def _similar(amount: int, reference: int) -> bool:
    return abs(amount - reference) <= max(TOLERANCE * reference, TOLERANCE_FLOOR_MINOR)


def _net_charges(rows: list[Charge]) -> list[tuple[date, int, Charge]]:
    """A payee's expenses with refunds netted off, as ``(date, net, row)``.

    Each refund reduces the latest expense dated on or before it (floor 0, any
    leftover dropped); a refund with no earlier expense is ignored. Expenses that
    net to zero are not charges.
    """
    ordered = sorted(rows, key=lambda row: (row.occurred_on, row.direction == "refund"))
    expenses: list[list] = []
    for row in ordered:
        if row.direction == "refund":
            if expenses:
                expenses[-1][1] = max(0, expenses[-1][1] - row.my_share_minor)
        else:
            expenses.append([row.occurred_on, row.my_share_minor, row])
    return [(on, net, row) for on, net, row in expenses if net > 0]


def _monthly_typical(charges: list[tuple[date, int, Charge]], as_of: date) -> int | None:
    sums: dict[date, list[int]] = defaultdict(list)
    for on, net, _ in charges:
        sums[windows.month_start(on)].append(net)
    month_sums: list[tuple[date, int]] = []
    for start in windows.recent_month_starts(as_of, MONTHLY_WINDOW):
        amounts = sums.get(start, [])
        if 1 <= len(amounts) <= MAX_CHARGES_PER_MONTH:
            month_sums.append((start, sum(amounts)))
    if len(month_sums) < MONTHLY_MIN:
        return None
    reference = _median([amount for _, amount in month_sums])
    in_band = [amount for _, amount in month_sums if _similar(amount, reference)]
    if len(in_band) < MONTHLY_MIN:
        return None
    # ``month_sums`` is oldest first: the three most recent follow a price change.
    return _median(in_band[-3:])


def _is_yearly(charges: list[tuple[date, int, Charge]], as_of: date) -> bool:
    if len(charges) < 2:
        return False
    (earlier_on, earlier_amount, _), (later_on, later_amount, _) = charges[-2], charges[-1]
    return (
        YEAR_MIN_DAYS <= (later_on - earlier_on).days <= YEAR_MAX_DAYS
        and _similar(earlier_amount, later_amount)
        and (as_of - later_on).days <= YEAR_MAX_DAYS
    )


def _classify(
    charges: list[tuple[date, int, Charge]], as_of: date
) -> tuple[Cadence, int, date] | None:
    last_on, last_amount, last_row = charges[-1]
    typical = _monthly_typical(charges, as_of)
    if typical is not None:
        return "monthly", typical, windows.add_months(last_on, 1)
    if _is_yearly(charges, as_of):
        return "yearly", last_amount, windows.add_months(last_on, 12)
    if (
        len(charges) == 1
        and (as_of - last_on).days <= YEAR_MAX_DAYS
        and _ANNUAL_WORDING.search(last_row.wording)
    ):
        return "likely_yearly", last_amount, windows.add_months(last_on, 12)
    return None


def detect(charges: Iterable[Charge], *, as_of: date) -> list[RecurringPayee]:
    """The payees that charge monthly or yearly (plus likely-yearly suggestions).

    Charges dated after ``as_of`` are ignored. Result order: monthly, then yearly,
    then likely-yearly; within a group the largest typical amount first, then label.
    """
    by_payee: dict[str, list[Charge]] = defaultdict(list)
    for charge in charges:
        if charge.occurred_on <= as_of:
            by_payee[charge.match_key].append(charge)

    found: list[RecurringPayee] = []
    for match_key, rows in by_payee.items():
        netted = _net_charges(rows)
        if not netted:
            continue
        verdict = _classify(netted, as_of)
        if verdict is None:
            continue
        cadence, typical, next_expected = verdict
        last_on, last_amount, last_row = netted[-1]
        found.append(
            RecurringPayee(
                match_key=match_key,
                label=last_row.label,
                cadence=cadence,
                typical_minor=typical,
                last_charged_on=last_on,
                last_minor=last_amount,
                next_expected_on=next_expected,
                head_id=last_row.head_id,
            )
        )
    found.sort(key=lambda p: (_GROUP_ORDER[p.cadence], -p.typical_minor, p.label))
    return found
