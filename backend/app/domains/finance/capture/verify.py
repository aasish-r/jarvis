"""Code verifies: what an extraction is allowed to become (#354).

:func:`assess` is the trust boundary between a model's reading of an email and
the ledger. It is pure (no database, no model) so every rule is unit-tested:

* **Kind first.** OTPs, statements (left for CAS, #359), failed/declined
  attempts, ``other`` and promos are evidence only. A promo that says money was
  spent is treated as an alert but always stages. A merchant receipt is kept for
  enrichment (#356) and never books on its own.
* **Amount proven.** The amount string must parse to paise *and* the body must
  state that same paise value as a money figure (``amounts.amount_in_body``).
  The same holds for an available balance. An unproven amount never becomes a
  row: the email stays evidence.
* **Sender proven.** A money-moving email needs a DKIM-authenticated bank
  domain (``trust.sender_class``); an investment confirmation may also come
  from its platform. Anything else is evidence only — a spoofed or promotional
  sender can never put a row in the ledger.
* **Identity proven.** Account digits and reference ids the model reports are
  kept only when they appear in the body, so an invented reference cannot merge
  two payments and invented digits cannot pick an account.
* **Then the gate.** A proven alert with an account, a clear type that agrees
  with the debit/credit direction and confidence ≥ :data:`AUTO_BOOK_CONFIDENCE`
  may book; otherwise it stages with the reasons recorded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.domains.finance.capture.amounts import amount_in_body, parse_amount_minor
from app.domains.finance.capture.extraction import MONEY_MOVING_KINDS, EmailExtraction
from app.domains.finance.capture.trust import institution_for_domain, sender_class
from app.domains.finance.money import format_inr

AUTO_BOOK_CONFIDENCE = 0.75
# An extracted date further than this from the received time is not believed;
# the row falls back to the received day.
DATE_WINDOW_BEFORE = timedelta(days=45)
DATE_WINDOW_AFTER = timedelta(days=1)
MIN_REFERENCE_CHARS = 8

IGNORED_KINDS = frozenset({"otp", "statement", "failed_or_declined", "other"})

# Outcomes of an assessment.
BOOK = "book"
STAGE = "stage"
EVIDENCE = "evidence"
IGNORE = "ignore"
RECEIPT = "receipt"

# Why a row stages or stays evidence (stored on the extraction JSON and in the
# reparse stats; the owner-facing question is derived from the first one).
NO_AMOUNT = "no_amount"
AMOUNT_UNVERIFIED = "amount_unverified"
SENDER_UNTRUSTED = "sender_untrusted"
PROMO_SAYS_SPENT = "promo_says_spent"
TYPE_UNCLEAR = "type_unclear"
TYPE_CONFLICT = "type_conflict"
LOW_CONFIDENCE = "low_confidence"
NO_ACCOUNT = "no_account"
INVESTMENT_UNPAIRED = "investment_unpaired"
POSSIBLE_DUPLICATE = "possible_duplicate"

_SPEND_RE = re.compile(
    r"\b(spent|debited|withdrawn|paid|purchase|txn|transaction)\b", re.IGNORECASE
)
_WS_RE = re.compile(r"\s+")

KIND_LABELS = {
    "bank_alert": "bank alert",
    "card_alert": "card alert",
    "upi_alert": "UPI alert",
    "merchant_receipt": "receipt",
    "investment_confirmation": "investment confirmation",
    "statement": "statement",
    "otp": "OTP",
    "promo": "promo",
    "failed_or_declined": "failed or declined",
    "other": "other mail",
}


@dataclass(frozen=True)
class Assessment:
    """What code proved about one extraction, and what it may become."""

    kind: str
    action: str
    reasons: tuple[str, ...] = ()
    sender_class: str | None = None
    sender_trusted: bool = False
    institution: str | None = None
    amount_minor: int | None = None
    amount_verified: bool = False
    balance_minor: int | None = None
    balance_verified: bool | None = None
    account_last4: str | None = None
    account_kind: str | None = None
    reference_id: str | None = None
    occurred_on: date | None = None
    booking_type: str | None = None
    confidence: float = 0.0
    extras: dict = field(default_factory=dict)

    def as_json(self) -> dict:
        return {
            "kind": self.kind,
            "action": self.action,
            "reasons": list(self.reasons),
            "sender_class": self.sender_class,
            "sender_trusted": self.sender_trusted,
            "amount_minor": self.amount_minor,
            "amount_verified": self.amount_verified,
            "balance_minor": self.balance_minor,
            "balance_verified": self.balance_verified,
            "account_last4": self.account_last4,
            "account_kind": self.account_kind,
            "reference_id": self.reference_id,
            "occurred_on": self.occurred_on.isoformat() if self.occurred_on else None,
            "booking_type": self.booking_type,
            "confidence": self.confidence,
            **self.extras,
        }


def _normalized(text: str) -> str:
    return _WS_RE.sub(" ", text).strip().lower()


def _last4_in_body(last4: str | None, body: str) -> str | None:
    if not last4:
        return None
    return last4 if re.search(rf"{re.escape(last4)}(?!\d)", body) else None


def _reference_in_body(reference: str | None, body: str) -> str | None:
    # A reference strong-merges payments, so it must be one that identifies a
    # payment: UPI RRNs, UTRs and IMPS refs are 12+ characters; a 6-digit card
    # authorisation code repeats across months and is not kept.
    if not reference or len(reference.strip()) < MIN_REFERENCE_CHARS:
        return None
    return reference if _normalized(reference) in _normalized(body) else None


def _bounded_date(value: date | None, received_at: datetime | None) -> date | None:
    if value is None or received_at is None:
        return value
    if received_at.date() - DATE_WINDOW_BEFORE <= value <= received_at.date() + DATE_WINDOW_AFTER:
        return value
    return None


def _booking_type(extraction: EmailExtraction, kind: str) -> str | None:
    if kind == "investment_confirmation":
        return "investment"
    if extraction.transaction_type:
        return extraction.transaction_type
    if extraction.direction == "debit":
        return "expense"
    if extraction.direction == "credit":
        return "refund" if kind == "card_alert" else "income"
    return None


def type_conflicts(direction: str | None, booking_type: str | None) -> bool:
    if direction == "debit":
        return booking_type in ("income", "refund")
    if direction == "credit":
        return booking_type in ("expense", "investment")
    return False


def assess(
    extraction: EmailExtraction,
    *,
    body: str,
    dkim_domain: str | None,
    received_at: datetime | None,
) -> Assessment:
    """Decide what one extraction may become. Pure; see the module docstring."""
    kind = extraction.kind
    klass = sender_class(dkim_domain)
    institution = institution_for_domain(dkim_domain)
    base = {"kind": kind, "sender_class": klass, "institution": institution}

    if kind == "merchant_receipt":
        receipt = extraction.receipt
        total = receipt.order_total if receipt and receipt.order_total else extraction.amount
        return Assessment(
            **base,
            action=RECEIPT,
            sender_trusted=klass in ("merchant", "bank"),
            amount_minor=parse_amount_minor(total),
            amount_verified=amount_in_body(total, body),
        )
    if kind in IGNORED_KINDS:
        return Assessment(**base, action=IGNORE)

    reasons: list[str] = []
    if kind == "promo":
        if not (extraction.amount and _SPEND_RE.search(body)):
            return Assessment(**base, action=IGNORE)
        reasons.append(PROMO_SAYS_SPENT)
    elif kind not in MONEY_MOVING_KINDS and kind != "investment_confirmation":
        return Assessment(**base, action=IGNORE)

    amount_minor = parse_amount_minor(extraction.amount)
    amount_verified = amount_in_body(extraction.amount, body)
    trusted = klass == "bank" or (kind == "investment_confirmation" and klass == "investment")
    balance_verified: bool | None = None
    balance_minor: int | None = None
    if extraction.available_balance:
        balance_verified = amount_in_body(extraction.available_balance, body)
        if balance_verified:
            balance_minor = parse_amount_minor(extraction.available_balance)
    account_kind = {"card_alert": "credit_card", "bank_alert": "bank", "upi_alert": "bank"}.get(
        kind
    )
    booking_type = _booking_type(extraction, kind)
    proven = {
        **base,
        "sender_trusted": trusted,
        "amount_minor": amount_minor if amount_verified else None,
        "amount_verified": amount_verified,
        "balance_minor": balance_minor,
        "balance_verified": balance_verified,
        "account_last4": _last4_in_body(extraction.account_last4, body),
        "account_kind": account_kind,
        "reference_id": _reference_in_body(extraction.reference_id, body),
        "occurred_on": _bounded_date(extraction.occurred_on, received_at),
        "booking_type": booking_type,
        "confidence": extraction.confidence,
    }

    if amount_minor is None or amount_minor <= 0:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, NO_AMOUNT))
    if not amount_verified:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, AMOUNT_UNVERIFIED))
    if not trusted:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, SENDER_UNTRUSTED))

    if booking_type is None:
        reasons.append(TYPE_UNCLEAR)
    elif type_conflicts(extraction.direction, booking_type):
        reasons.append(TYPE_CONFLICT)
    if extraction.confidence < AUTO_BOOK_CONFIDENCE:
        reasons.append(LOW_CONFIDENCE)
    if kind != "investment_confirmation" and proven["account_last4"] is None:
        reasons.append(NO_ACCOUNT)
    return Assessment(**proven, action=STAGE if reasons else BOOK, reasons=tuple(reasons))


def summary_for(assessment: Assessment, merchant: str | None) -> str:
    """A header-style line for the evidence drawer: no body text, no names.

    ``"HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels"``. The amount appears
    only when it was proven; a counterparty (possibly a person) never does.
    """
    label = KIND_LABELS.get(assessment.kind, "mail")
    head = f"{assessment.institution} {label}" if assessment.institution else label.capitalize()
    if not assessment.sender_trusted and assessment.action == EVIDENCE:
        head = f"{head} (sender not verified)"
    parts = [head]
    if assessment.amount_verified and assessment.amount_minor:
        parts.append(format_inr(assessment.amount_minor))
    if merchant:
        parts.append(merchant.strip()[:80])
    return " · ".join(parts)[:255]
