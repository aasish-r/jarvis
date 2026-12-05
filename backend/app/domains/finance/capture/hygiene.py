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

# Cash out of an ATM: "ATM withdrawal", "CASH WDL", "NFS*CASH WDL*43", "cash withdrawal".
# Cash is Spent the day it is withdrawn (#566); it is never "money moved". A deposit
# ("cash deposit") never matches.
_CASH_RE = re.compile(
    r"\batm\s*(?:withdrawal|wdl|cash)\b|\bnfs\b[\s*]*cash\b|\bcash\s*(?:withdrawal|wdl)\b"
    r"|\bwithdrawal\s+(?:at|from)\s+atm\b|\bwithdrawn\s+(?:at|from)\s+(?:an?\s+)?atm\b"
    r"|\bcash\s+withdrawn\b",
    re.IGNORECASE,
)

# "...debited ... at ATM": the transaction sentence itself says an ATM paid it out.
# Matched against ``transaction_text`` only, never a payee (a bare "ATM" in a footer or
# an address is nothing).
_AT_ATM_RE = re.compile(r"\b(?:at|from)\s+(?:an?\s+)?atm\b", re.IGNORECASE)

# The sentence of a mail that carries the transaction: it says the money moved. A
# footer (a limit, "Not you? ... BLOCK DEBIT CARD ...", a promo) never does.
# Never split after an abbreviation ("Debit Card No. XX2314", "Rs. 500", "A/c no. 1234").
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\bNo)(?<!\bno)(?<!\bNO)(?<!\bRs)(?<!\bINR)(?<!\bRs)(?<!\bAvl)(?<!\bBal)"
    r"(?<!\bAcc)(?<!\bAcct)(?<!\bA/c)(?<!\ba/c)(?<!\bDr)(?<!\bCr)(?<=[.!?])\s+(?=[A-Z][a-z])|\n+|;\s*"
)
_TRANSACTION_VERB_RE = re.compile(
    r"\b(?:used|using|debited|spent|withdrawal|withdrawn|wdl|paid|purchase)\b", re.IGNORECASE
)
_PAID_VERB_RE = re.compile(r"\b(?:used|using|debited|spent|paid|purchase)\b", re.IGNORECASE)
# A footer phrase ends the transaction part: cut from it to the end of the sentence.
_FOOTER_CUT_RE = re.compile(
    r"\bblock\b|\bnot\s+you\b|\bdid\s+not\b|\bsms\b|\bcall\b|\bapply\b"
    r"|\boffers?\b|\bearn\b|\brewards?\b|\bcashback\b|\bvisit\b|\breport\b",
    re.IGNORECASE,
)
# A limit phrase ("daily limit Rs 50,000", "daily cash withdrawal limit is ...") ends the
# transaction part too; ``;`` is a sentence boundary, so "...on 14-11-26; daily limit ..."
# keeps what came before it.
_FOOTER_DROP_RE = re.compile(r"\blimits?\b", re.IGNORECASE)


def transaction_text(body: str | None) -> str:
    """Only the part(s) of a mail that carry the transaction, never a footer."""
    if not body:
        return ""
    parts = []
    for sentence in _SENTENCE_SPLIT_RE.split(body):
        cut = _FOOTER_CUT_RE.search(sentence)
        kept = sentence[: cut.start()] if cut else sentence
        limit = _FOOTER_DROP_RE.search(kept)
        if limit:
            # "...at SWIGGY; daily limit Rs 50,000": keep what came before the limit, but
            # only when it was a transaction ("daily cash withdrawal" before "limit" is not).
            kept = kept[: limit.start()]
            if not _PAID_VERB_RE.search(kept):
                continue
        if _TRANSACTION_VERB_RE.search(kept):
            parts.append(kept.strip())
    return " ".join(parts)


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


def says_cash_withdrawal(*texts: str | None, body: str | None = None) -> bool:
    """The payee, merchant or title, or the mail's transaction sentence, says cash left
    at an ATM. Never a footer ("daily cash withdrawal limit") and never a deposit."""
    sentence = transaction_text(body)
    if sentence and _AT_ATM_RE.search(sentence) and re.search(r"\bdebit(?:ed)?\b", sentence, re.I):
        return True
    return any(_CASH_RE.search(text) for text in (*texts, sentence) if text)
