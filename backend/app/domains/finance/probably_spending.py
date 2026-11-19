"""Probably spending: which waiting rows are most likely real spending (#526).

Spent stays proven-only. A ``needs_review`` expense counts toward this separate,
labelled estimate only when every reason it staged for is an ordinary "we could
not confirm it" one, and its text does not read as own money moving. Pure: the
owner-scoped query lives in ``service.probably_spending``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.domains.finance.capture import hygiene, verify

# Reasons that disqualify a row. own_money imports service, so its two literals
# are spelled here (own_money.SELF_UNPAIRED, own_money.CARD_UNKNOWN).
EXCLUDED_REASONS = frozenset(
    {
        # type / own-money questions
        verify.LOW_CONFIDENCE,
        verify.TYPE_UNCLEAR,
        verify.TYPE_CONFLICT,
        verify.INVESTMENT_UNPAIRED,
        "self_transfer_unpaired",
        "card_unknown",
        # possible duplicate
        verify.POSSIBLE_DUPLICATE,
        # amount not proven
        verify.NO_AMOUNT,
        verify.AMOUNT_UNVERIFIED,
        verify.AMOUNT_UNANCHORED,
        verify.AMOUNT_AMBIGUOUS,
        # a declined / failed mail is not "most likely real spending"
        verify.FAILURE_LANGUAGE,
    }
)


@dataclass(frozen=True)
class ProbablySpending:
    """The estimate for one month: summed My share and the rows behind it."""

    minor: int
    count: int


def qualifies(
    *,
    direction: str,
    reasons: Iterable[str] | None,
    counterparty: str | None,
    merchant: str | None,
    title: str | None,
    tags: Iterable[str] | None,
) -> bool:
    """Whether a waiting row (already known to be ``needs_review``) is probably spending."""
    if direction != "expense":
        return False
    reasons = list(reasons or ())
    if not reasons or EXCLUDED_REASONS.intersection(reasons):
        return False
    if hygiene.says_moved(counterparty, merchant, title):
        return False
    if hygiene.reads_card_bill(counterparty, merchant):
        return False  # a card bill is money moved, whatever the model tagged it
    return not hygiene.has_own_money_tag(tags)
