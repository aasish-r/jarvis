"""Money hygiene: own-money wording and repeat charges that must not count as spending.

Pure patterns, shared by capture (``own_money.classify``, ``pipeline``'s related-
duplicate match) and the one-time question backfill. Nothing here touches the
database or decides a type on its own: a hit either stages the deterministic
"spending or money moved?" question or the existing ``possible_duplicate`` one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# Tags capture and the model give to a row that is probably the owner's own money
# moving: a loan repayment, a transfer. "credit-card" is deliberately absent: the
# model uses it for "paid by credit card" on an ordinary purchase. A card *bill* is
# recognised by its payee wording (``reads_card_bill``, ``own_money.classify``).
OWN_MONEY_TAGS = frozenset({"loan", "transfer"})
# "Transfer to payee Car", "Card payment to RVAN Ventures": wording that says money
# was sent somewhere without saying whose it is.
_MOVED_WORDING_RE = re.compile(
    r"^\s*(?:fund\s+)?(?:transfer|trf)\s+to\s+payee\b|\bcard\s+payment\s+to\b", re.IGNORECASE
)
_CARD_BILL_RE = re.compile(
    r"\bcred\b|\bbank\s+credit\s?card\b|\b(?:credit\s?card|cc|card)\s+(?:payment|bill|pymt|dues?)\b"
    r"|\bsupercard\b",
    re.IGNORECASE,
)
_TOLL_RE = re.compile(r"\btoll\b|\bplaza\b|\bfastag\b|\bnhai\b", re.IGNORECASE)

TOLL_TAG = "toll"


def says_moved(*texts: str | None) -> bool:
    """The payee reads as a transfer or card payment with no known recipient."""
    return any(_MOVED_WORDING_RE.search(text) for text in texts if text)


def reads_card_bill(*texts: str | None) -> bool:
    return any(_CARD_BILL_RE.search(text) for text in texts if text)


def reads_toll(*texts: str | None) -> bool:
    return any(_TOLL_RE.search(text) for text in texts if text)


def has_own_money_tag(tags: Iterable[str] | None) -> bool:
    return bool(OWN_MONEY_TAGS & set(tags or ()))
