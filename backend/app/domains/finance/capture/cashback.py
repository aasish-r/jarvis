"""Cashback on a card credit (#527): proved from the bank's own words, never guessed.

A credit on a credit card books as a ``refund``. It is *cashback* — card value
rather than money back from a merchant — only when the alert's wording ties
cashback, a reward-points redemption or a fee reversal to the credit itself
(credited / reversed / redeemed / refunded). Offers and promo footers ("get 5%
cashback", "earn up to 10%") never qualify, and neither do safety-boilerplate
sentences. One sentence has to carry both halves, so a refund followed by a promo
line stays a plain refund. Pure: no I/O, no model.
"""

from __future__ import annotations

import re

from app.domains.finance.capture import verify

_FLAGS = re.IGNORECASE
# What the credit is called: cashback, a reward-points redemption, a fee reversal.
_CASHBACK_RE = re.compile(r"\bcash ?back\b", _FLAGS)
_REDEMPTION_RE = re.compile(
    r"\bredemption\b|\bredeem(?:ed|ing)?\b.{0,40}\b(?:reward|points?)\b"
    r"|\b(?:reward|points?)\b.{0,40}\bredeem(?:ed|ing)?\b",
    _FLAGS,
)
_FEE_RE = re.compile(r"\b(?:annual|joining|membership|renewal)\s+fees?\b", _FLAGS)
_REVERSED_RE = re.compile(r"\brevers(?:ed|al)\b|\brefund(?:ed)?\b", _FLAGS)
_WAIVED_RE = re.compile(r"\bwaive[dr]?\b|\bwaiver\b", _FLAGS)
# The money reaching the card.
_CREDIT_RE = re.compile(r"\bcredit(?:ed)?\b|\bprocessed\b|\breceived\b|\bposted\b", _FLAGS)
_CREDITED_RE = re.compile(r"\bcredit(?:ed)?\b", _FLAGS)
# Promotional wording: an offer is not a credit.
_OFFER_RE = re.compile(
    r"%|\b(?:get|earn|earning|up ?to|offers?|avail|win|enjoy|extra|spend)\b", _FLAGS
)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_RUPEE_STOP_RE = re.compile(r"\b(rs|inr)\.\s*", _FLAGS)  # "Rs. 2,500" is not a sentence end


def _sentence_proves(sentence: str) -> bool:
    if _OFFER_RE.search(sentence):
        return False
    if _CASHBACK_RE.search(sentence) or _REDEMPTION_RE.search(sentence):
        return bool(_CREDIT_RE.search(sentence))
    if _FEE_RE.search(sentence):
        return bool(
            _REVERSED_RE.search(sentence)
            or (_WAIVED_RE.search(sentence) and _CREDITED_RE.search(sentence))
        )
    return False


def says_cashback(body: str | None) -> bool:
    """The body proves a credit is cashback, a reward redemption or a fee reversal."""
    text = _RUPEE_STOP_RE.sub(r"\1 ", verify.strip_safety(body or ""))
    return any(_sentence_proves(sentence) for sentence in _SENTENCE_RE.split(text))
