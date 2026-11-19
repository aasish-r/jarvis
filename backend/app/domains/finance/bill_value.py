"""A Bill's value ledger for its current cycle: pure arithmetic (#520).

No DB, no clock. The service gathers the rows (payments, manual value links, the
Expenses a benefit rule matches, the cashback credits on the Bill's card) and hands
them here; this module turns them into **paid**, **got back** (saved + earned),
**net** and **last used**.

Derived value is computed on every read, never stored. The only stored value is
the owner's manual link, and a manual link always wins: a derived entry for an
Expense the owner already linked to the same Bill is dropped, so one Expense never
counts twice for one Bill.

Seams for later sources (#528 card statements): ``extra_earned`` and ``extra_paid``
take already-derived entries / amounts. An entry that carries a ``transaction_id``
is deduped against manual links the same way cashback rows are.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.domains.finance.normalize import payee_match_key

ValueKind = Literal["saved", "earned"]

BENEFIT_KINDS = ("percent_off",)
_MAX_RATE = 0.9


@dataclass(frozen=True)
class Entry:
    """One thing a Bill gave back: ``kind`` is saved or earned."""

    kind: ValueKind
    amount_minor: int
    occurred_on: date
    transaction_id: str | None = None
    derived: bool = False


@dataclass(frozen=True)
class RuleRow:
    """An Expense (``sign`` +1) or refund (``sign`` -1) that matched a benefit rule."""

    transaction_id: str
    occurred_on: date
    amount_minor: int
    sign: int = 1


@dataclass(frozen=True)
class CashbackRow:
    transaction_id: str
    occurred_on: date
    amount_minor: int


@dataclass(frozen=True)
class ValueLedger:
    paid_minor: int
    saved_minor: int
    earned_minor: int
    got_back_minor: int
    net_minor: int
    """Got back minus paid; positive means the Bill has paid for itself."""
    last_used_on: date | None
    """The latest day this cycle value came back; null when nothing has."""


def clean_benefit_rule(rule: dict | None) -> dict | None:
    """A benefit rule as stored: empty clears it; anything unusable is a ValueError."""
    if not rule:
        return None
    kind = rule.get("kind")
    if kind not in BENEFIT_KINDS:
        raise ValueError(f"A benefit rule's kind must be one of {', '.join(BENEFIT_KINDS)}.")
    try:
        rate = float(rule.get("rate"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError("A percent_off benefit rule needs a rate such as 0.10.") from None
    if not 0 < rate <= _MAX_RATE:
        raise ValueError("A benefit rule's rate is a fraction between 0 and 0.9 (0.10 = 10% off).")
    key = " ".join(str(rule.get("payee_match_key") or "").lower().split())
    if not key and rule.get("payee"):
        # Words as the owner types them ("Pantaloons Store"): normalised like a row's payee.
        key = payee_match_key(str(rule["payee"])) or ""
    if len(key) < 3:
        raise ValueError("A benefit rule needs the payee_match_key of the payee it applies to.")
    return {"kind": kind, "rate": rate, "payee_match_key": key}


def rule_saving(rule: dict, paid_minor: int) -> int:
    """What a ``percent_off`` rule saved on a payment of ``paid_minor``:
    ``paid / (1 - rate) - paid``, rounded to the paisa."""
    rate = float(rule["rate"])
    return round(paid_minor / (1 - rate)) - paid_minor


def _in_cycle(day: date, cycle_start: date, through: date) -> bool:
    return cycle_start < day <= through


def bill_value_ledger(
    *,
    cycle_start: date,
    through: date,
    payments: Iterable[int],
    manual: Iterable[Entry] = (),
    rule: dict | None = None,
    rule_rows: Iterable[RuleRow] = (),
    cashback: Iterable[CashbackRow] = (),
    extra_earned: Iterable[Entry] = (),
    extra_paid: Iterable[int] = (),
) -> ValueLedger:
    """The value ledger of one Bill for the cycle ``(cycle_start, through]``.

    ``payments`` are the amounts that paid the Bill this cycle. ``manual`` links
    count when dated in the cycle. ``rule_rows`` (with the ``rule`` that matched
    them) derive a saving each; a refund's row (``sign`` -1) takes its saving back,
    and the saved total never goes below zero. ``cashback`` credits are earned.
    A derived entry whose Expense carries a manual link is dropped.
    """
    manual_entries = [e for e in manual if _in_cycle(e.occurred_on, cycle_start, through)]
    linked = {e.transaction_id for e in manual_entries if e.transaction_id}

    derived: list[Entry] = []
    if rule is not None:
        for row in rule_rows:
            if row.transaction_id in linked or not _in_cycle(row.occurred_on, cycle_start, through):
                continue
            saving = rule_saving(rule, row.amount_minor) * row.sign
            if saving:
                derived.append(Entry("saved", saving, row.occurred_on, row.transaction_id, True))
    for credit in cashback:
        if credit.transaction_id in linked or not _in_cycle(
            credit.occurred_on, cycle_start, through
        ):
            continue
        derived.append(
            Entry("earned", credit.amount_minor, credit.occurred_on, credit.transaction_id, True)
        )
    for entry in extra_earned:
        if entry.transaction_id in linked or not _in_cycle(entry.occurred_on, cycle_start, through):
            continue
        derived.append(entry)

    entries = manual_entries + derived
    saved = max(0, sum(e.amount_minor for e in entries if e.kind == "saved"))
    earned = sum(e.amount_minor for e in entries if e.kind == "earned")
    paid = sum(payments) + sum(extra_paid)
    got_back = saved + earned
    used = [e.occurred_on for e in entries if e.amount_minor > 0]
    return ValueLedger(
        paid_minor=paid,
        saved_minor=saved,
        earned_minor=earned,
        got_back_minor=got_back,
        net_minor=got_back - paid,
        last_used_on=max(used) if used else None,
    )
