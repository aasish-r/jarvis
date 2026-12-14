"""Code verifies: what an extraction is allowed to become (#354).

:func:`assess` is the trust boundary between a model's reading of an email and
the ledger. It is pure (no database, no model) so every rule is unit-tested. It
reads the body exactly as the model saw it (``extraction.model_view``: sanitised
and truncated), so nothing past the cut can prove anything.

* **Kind first.** OTPs, statements (left for CAS, #359), failed/declined
  attempts, ``other`` and promos are evidence only. A promo that says money was
  spent is treated as an alert but always stages. A merchant receipt is kept for
  enrichment (#356) and never books on its own.
* **Body guard.** Whatever the model says, a body that talks about an OTP is
  ignored, and one that says declined / failed / reversed / not processed /
  unsuccessful can only stage. "Never share your OTP" footers do not count.
* **Amount proven and anchored.** The amount must parse to paise and the body
  must state that same rupee value (``amounts.amount_in_body``). When the body
  states more than one distinct rupee figure, the amount must be the one a
  transaction verb points at (``amounts.anchor``), else it stages
  ``amount_unanchored``; if verbs point at more than one figure it stages
  ``amount_ambiguous``. A balance counts only when a balance word points at it.
  An unproven amount never becomes a row: the email stays evidence.
* **Sender proven.** A money-moving email needs a DKIM-authenticated bank
  domain (``trust.sender_class``); an investment confirmation may also come
  from its platform. Anything else is evidence only.
* **Identity proven.** Last-4 digits count only in a masked/ending context
  (``XX1234``, ``**1234``, ``ending 1234``, ``A/c 1234``, ``card no 1234``). A
  reference needs ≥ 8 digits on a token boundary, not masked and not an account
  number, so an invented reference cannot merge two payments.
* **Direction from the verb.** The verb anchoring the amount says debit or
  credit; that wins over the model's direction, and a disagreement with the
  model's type stages ``type_conflict``. No direction at all stages
  ``type_unclear``.
* **FASTag tolls** (``fastag.read``): a toll's account is the tag (kind
  ``wallet``, the vehicle's last four digits) and it is a charge by definition.
  An issuer alert whose subject says FASTag, read as spending at a toll plaza the
  body names, is a toll too (``fastag.read_cued``), on the issuer's tag when no
  vehicle is read.
* **Whose account.** The digits are the owner's own (``account_owned``) when the
  bank's own alert says so: the owner's account in its own words ("debited from
  your A/c XX9556", "credited to your account XX1234", ``own_last4``), the card's
  own charge alert ("your … Credit Card ending 9649", "Card no. XX8003"), or the
  tag a toll was charged to. Never an add-on / secondary card, never digits that
  are only the other leg's ("to A/c XX4321"). The account is then confirmed
  without a question.
* **Which kind.** A card alert is on a credit card. A bank or UPI alert is on a
  bank account unless the bank says the money moved on the owner's credit card (a
  UPI payment with a RuPay credit card, ``own_card_last4``): then it is on the card.
* **Wallet mail** (#544, ``trust.wallet_signer``: Amazon Pay). The wallet's own
  "payment … successful" mail is a debit on the wallet, and its "refund / cashback
  … to your Amazon Pay balance" mail a credit, both on the wallet account only
  (kind ``wallet``, no digits, the owner's by construction). The amount is proven
  and anchored like any alert; a payment whose body says it failed never books,
  and one that names another instrument (UPI, a card, a bank account, Pay Later)
  and not the balance is left to that instrument's own alert (the mail stays a
  merchant's). Anything else the wallet mails falls through as a merchant's.
* **Then the gate.** A proven alert with an account and a clear type may book.
  A debit verb proves the direction, not the type, so the model's confidence <
  :data:`AUTO_BOOK_CONFIDENCE` stages the row — unless the model called it spending
  and it is a spend by nature (a charge on the card itself, or a toll); otherwise
  it stages with the reasons recorded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.domains.finance.capture import fastag
from app.domains.finance.capture.amounts import (
    amount_in_body,
    anchor,
    normalize_text,
    parse_amount_minor,
)
from app.domains.finance.capture.extraction import (
    MONEY_MOVING_KINDS,
    EmailExtraction,
    model_view,
)
from app.domains.finance.capture.trust import (
    NON_BANK_INSTITUTIONS,
    institution_for_domain,
    sender_class,
    wallet_signer,
)
from app.domains.finance.money import format_inr

_NOT_A_CARD_CHARGE_RE = re.compile(
    r"\bdebit\s*card\b|\batm\b|\bcash\s*(?:withdrawal|withdrawn|advance)\b|\bwithdrawn\b",
    re.IGNORECASE,
)

# A bank alert about a card bill is about the card, not the savings account.
_CARD_BILL_RE = re.compile(r"\bcredit\s*card\b|\bcard\s*(?:bill|payment|dues?)\b", re.IGNORECASE)
# The owner's debit card as the instrument, in the bank's words ("using your HDFC Bank
# Debit Card ending 2314", "debited from your HDFC Bank Debit Card"). A debit card is
# a way into a bank account: its digits are the card's, never the account's.
_OWN_DEBIT_CARD_RE = re.compile(r"\byour\b(?:\s+[A-Za-z]+){0,4}?\s+debit\s*card\b", re.IGNORECASE)
_CREDIT_CARD_RE = re.compile(r"\bcredit\s*card\b", re.IGNORECASE)
# A time of day as written ("10:17:09", "15:55", "3:55 PM").
_TIME_OF_DAY_RE = re.compile(
    r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)(?:\s*([ap])\.?\s*m\b)?", re.IGNORECASE
)

AUTO_BOOK_CONFIDENCE = 0.75
# An extracted date further than this from the received time is not believed;
# the row falls back to the received day.
DATE_WINDOW_BEFORE = timedelta(days=45)
DATE_WINDOW_AFTER = timedelta(days=1)
MIN_REFERENCE_DIGITS = 8

IGNORED_KINDS = frozenset({"otp", "statement", "failed_or_declined", "other"})

# Outcomes of an assessment.
BOOK = "book"
STAGE = "stage"
EVIDENCE = "evidence"
IGNORE = "ignore"
RECEIPT = "receipt"

# Why a row stages or stays evidence (stored on the candidate and the extraction
# JSON and counted by reparse; the owner-facing question comes from the first).
NO_AMOUNT = "no_amount"
AMOUNT_UNVERIFIED = "amount_unverified"
AMOUNT_UNANCHORED = "amount_unanchored"
AMOUNT_AMBIGUOUS = "amount_ambiguous"
SENDER_UNTRUSTED = "sender_untrusted"
PROMO_SAYS_SPENT = "promo_says_spent"
FAILURE_LANGUAGE = "failure_language"
OTP_LANGUAGE = "otp_language"
TYPE_UNCLEAR = "type_unclear"
TYPE_CONFLICT = "type_conflict"
LOW_CONFIDENCE = "low_confidence"
NO_ACCOUNT = "no_account"
NEW_ACCOUNT = "new_account"
INVESTMENT_UNPAIRED = "investment_unpaired"
POSSIBLE_DUPLICATE = "possible_duplicate"

# Reasons a platform confirmation can answer (it proves the type, nothing else).
TYPE_ONLY_REASONS = frozenset({TYPE_UNCLEAR, TYPE_CONFLICT, LOW_CONFIDENCE})

_SPEND_RE = re.compile(
    r"\b(spent|debited|withdrawn|paid|purchase|txn|transaction)\b", re.IGNORECASE
)
# Safety boilerplate ("Never share your OTP", "We will never call you for your
# PIN", "Beware of fraud") is dropped sentence by sentence before the OTP check,
# so a genuine alert carrying it is never mistaken for an OTP mail.
_SAFETY_SENTENCE_RE = re.compile(
    r"\bnever\s+(?:ask|call|request)s?\b|\bnever\s+give\b|\bbeware\b|\bwill\s+never\b"
    r"|\b(?:never|do not|don't|dont|not to|please do not)\s+(?:share|disclose|reveal)\b",
    re.IGNORECASE,
)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_OTP_RE = re.compile(r"\bOTP\b|one[- ]time (?:password|pin)", re.IGNORECASE)
# An OTP cue next to a 4–8 digit code is an OTP mail even inside boilerplate
# ("Do not share OTP 482913 for Rs 500"); helplines (1800/1860 …) are not codes.
_OTP_CODE_RE = re.compile(
    r"(?:\bOTP\b|one[- ]time (?:password|pin)|verification code|secure code|\bPIN\b)"
    r"[^.\n\d]{0,40}(?<!\d)(?!18[06]0)\d{4,8}(?!\d)"
    r"|(?<!\d)(?!18[06]0)\d{4,8}(?!\d)[^.\n\d]{0,30}"
    r"(?:\bOTP\b|one[- ]time (?:password|pin)|verification code|secure code)",
    re.IGNORECASE,
)
# Free-text cells an attacker controls in a bank's own alert.
_REMARK_RE = re.compile(
    r"\b(?:remarks?|narration|info|description|desc|particulars|note|message)\s*[:\-][^\n]{0,120}",
    re.IGNORECASE,
)
_FAILURE_RE = re.compile(
    r"\bdeclined\b|\bfailed\b|\breversed\b|\breversal\b|not been processed|\bunsuccessful\b",
    re.IGNORECASE,
)
_LAST4_CONTEXT = r"(?:[x*•]{2}|\bending(?:\s+with)?|\ba/c|\bacct|\bacc\b|card|\baccount)"
# After the account word: "no." / "number" / ":" and any mask, then the digits.
# A mask may lead with real digits ("1234XXXX9947"): they are not the tail.
_LAST4_TAIL = (
    r"[\s:#.\-]*(?:(?:no|number|num)\b\.?[\s:#.\-]*)?"
    r"(?:\d{4}[\s\-]*(?=[x*•]))?(?:[x*•][\s\-]*)*"
)
# The owner's own account, said as such ("from account 9556", "your A/c **9556",
# "credited to your a/c no. XX9556"): code reads it when the model gave none.
_OWN_CONTEXT = (
    rf"(?:\ba/c|\bacct|\bacc\b|\baccount|\bcard|\bending(?:\s+with)?){_LAST4_TAIL}"
    r"(?<!\d)(?P<last4>\d{4})(?!\d)(?![x*•])"  # "1234XXXX" is a mask lead, not the tail
)
# Money leaves the owner's account "from" it and arrives "to" / "in" it; on a
# credit the payer's account ("from account 5678") is never the owner's.
_OWN_DEBIT_RE = re.compile(
    r"\b(?:from|your|in)\b(?:\s+(?!(?:to|by|of|towards|for|at)\b)[A-Za-z]+){0,3}?\s*"
    + _OWN_CONTEXT,
    re.IGNORECASE,
)
# The net-banking phrasing leads with the account: "ICICI Bank Account XX9947 has
# been debited". A mask is required, so a bare number there is never taken.
_OWN_SUBJECT_RE = {
    verb: re.compile(
        r"(?:\ba/c|\bacct|\bacc\b|\baccount)[\s:#.\-]*(?:(?:no|number|num)\b\.?[\s:#.\-]*)?"
        r"(?:\d{4}[\s\-]*(?=[x*•]))?(?:[x*•][\s\-]*)+(?P<last4>\d{4})(?!\d)"
        rf"\s+(?:(?:has|have)\s+been\s+|is\s+|was\s+)?{verb}\b",
        re.IGNORECASE,
    )
    for verb in ("debited", "credited")
}
_OWN_CREDIT_RE = re.compile(
    r"\b(?:to|your|in)\b(?:\s+(?!(?:from|by|of)\b)[A-Za-z]+){0,3}?\s*" + _OWN_CONTEXT,
    re.IGNORECASE,
)
# The owner's credit card as the instrument money moved on, in the bank's words: a
# UPI payment made with a RuPay credit card ("debited from your HDFC Bank RuPay
# Credit Card XX1308"; a refund "credited to your … Credit Card XX1308"). The words
# between never say where money went ("to", "towards", "for"), so a card that is
# only a bill payment's other leg ("from A/c XX9556 to HDFC Bank Credit Card
# XX1308") is never read here: "A/c XX9556" breaks the run of words.
_CARD_WORDS = r"(?:\s+(?!(?:to|towards|for|at|by|of|via)\b)[A-Za-z]+){0,5}?\s+credit\s*card\b"
_CARD_DIGITS = (
    rf"{_LAST4_TAIL}(?:ending(?:\s+with)?\s*)?(?:[x*•][\s\-]*)*"
    r"(?<!\d)(?P<last4>\d{4})(?!\d)(?![x*•])"
)
_OWN_CARD_RE = {
    "debit": re.compile(rf"\b(?:from|on)\b{_CARD_WORDS}{_CARD_DIGITS}", re.IGNORECASE),
    "credit": re.compile(rf"\b(?:to|towards|in|into)\b{_CARD_WORDS}{_CARD_DIGITS}", re.IGNORECASE),
}
_ACCOUNT_BEFORE_RE = re.compile(
    r"(?:[x*•]{2,}[\s\-]*|(?:a/c|acct|account|card|ending)\W*(?:no\.?)?\W*)$", re.IGNORECASE
)
_WS_RE = re.compile(r"\s+")
# A card someone else holds on the owner's account: its digits prove nothing.
_ADD_ON_RE = re.compile(
    r"\badd[\s\-]?on\b|\bsecondary\b|\bsupplementary\b|\badditional\s+card", re.IGNORECASE
)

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
    "balance_notice": "balance notice",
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
    direction: str | None = None
    # A credit verb outside sender-controlled text points at the amount.
    credit_proven: bool = False
    booking_type: str | None = None
    confidence: float = 0.0
    # The bank's own alert says these digits are the owner's own account or card.
    account_owned: bool = False
    # A digit-less alert may be pinned to the owner's one account at the sender's bank:
    # a bank's own alert about money on that kind of account (see ``assess``).
    sender_account_ok: bool = False
    # The masked 3-digit tail the body names ("Account XX947"), never a last-4.
    account_tail: str | None = None
    # When the bank says the money moved ("10:17" or "10:17:09", 24-hour), only when
    # the body states that time: two alerts that state different times are two payments.
    stated_time: str | None = None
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
            "direction": self.direction,
            "credit_proven": self.credit_proven,
            "booking_type": self.booking_type,
            "confidence": self.confidence,
            "account_owned": self.account_owned,
            "account_tail": self.account_tail,
            "stated_time": self.stated_time,
            **self.extras,
        }


def _normalized(text: str) -> str:
    return _WS_RE.sub(" ", text).strip().lower()


def last4_in_body(last4: str | None, body: str) -> str | None:
    """``last4`` only when the body shows it in a masked/ending account context."""
    last4 = normalize_text(last4)
    if not last4 or not last4.isdigit():
        return None
    pattern = rf"{_LAST4_CONTEXT}{_LAST4_TAIL}(?<!\d){last4}(?!\d)"
    return last4 if re.search(pattern, body, re.IGNORECASE) else None


# "Account XX947": a masked three-digit tail, never a last-4 (a phone number or
# "SMS BLOCK 947" has no account word and mask before it).
_TAIL_RE = re.compile(
    r"(?:\ba/c|\bacct|\bacc\b|\baccount)[\s:#.\-]*(?:(?:no|number|num)\b\.?[\s:#.\-]*)?"
    r"[x*•]{2,}[\s\-]*(?<!\d)(?P<tail>\d{3})(?!\d)",
    re.IGNORECASE,
)


def account_tail(body: str) -> str | None:
    """The one masked 3-digit account tail the body states ("Account XX947"), else ``None``.

    Two different tails leave it unknown. It narrows which of the owner's accounts
    at the sender's bank is meant; it is never a last-4.
    """
    found = {match.group("tail") for match in _TAIL_RE.finditer(body)}
    return found.pop() if len(found) == 1 else None


def own_last4(body: str, *, direction: str | None = None) -> str | None:
    """The one own-account last-4 the body states ("from account 9556"), else ``None``.

    Unmasked digits count only right after an account word and only as exactly
    four digits; a body naming two different accounts leaves it unknown. On a
    credit the owner's account is the one money went "to" / "in", never "from".
    """
    pattern = _OWN_CREDIT_RE if direction == "credit" else _OWN_DEBIT_RE
    subject = _OWN_SUBJECT_RE["credited" if direction == "credit" else "debited"]
    found = {match.group("last4") for rx in (pattern, subject) for match in rx.finditer(body)}
    return found.pop() if len(found) == 1 else None


def own_card_last4(body: str, *, direction: str | None = None) -> str | None:
    """The one credit card the bank says money moved on, else ``None`` (tracker #4).

    "debited from your HDFC Bank RuPay Credit Card XX1308" (a UPI payment made with
    the card); on a credit, the card money went "to" / "towards" / "in". Never when
    the body also names a different own account ("from your A/c XX9556"): the card
    is then the other leg (a bill payment).
    """
    pattern = _OWN_CARD_RE["credit" if direction == "credit" else "debit"]
    found = {match.group("last4") for match in pattern.finditer(body)}
    if len(found) != 1:
        return None
    card = found.pop()
    return card if own_last4(body, direction=direction) in (None, card) else None


def on_debit_card(body: str) -> bool:
    """The bank says the money moved on the owner's debit card, and names no credit card.

    "Thank you for using your HDFC Bank Debit Card ending 2314 for ATM withdrawal",
    "Rs.3040.00 is debited from your HDFC Bank Debit Card ending 2314 at …".
    """
    return bool(_OWN_DEBIT_CARD_RE.search(body)) and not _CREDIT_CARD_RE.search(body)


def _time_of(match: re.Match) -> str:
    hour, minute, second, meridiem = match.groups()
    hour_24 = int(hour) % 12 + (12 if meridiem.lower() == "p" else 0) if meridiem else int(hour)
    stamp = f"{hour_24:02d}:{minute}"
    return f"{stamp}:{second}" if second else stamp


def stated_time(text: str | None, body: str) -> str | None:
    """The time of day the model read (``"10:17:09"``, 24-hour), as the body states it,
    else ``None``: a time the body never says proves nothing."""
    match = _TIME_OF_DAY_RE.search(text or "")
    if match is None:
        return None
    wanted = _time_of(match)
    in_body = {
        found
        for found in (_time_of(each) for each in _TIME_OF_DAY_RE.finditer(body))
        if found[:5] == wanted[:5] and (len(wanted) < 8 or found == wanted)
    }
    return in_body.pop() if len(in_body) == 1 else None


def same_moment(left: str | None, right: str | None) -> bool:
    """Whether two stated times may be one moment: unknown on either side may be,
    otherwise the same minute, and the same second when both state seconds."""
    if not left or not right:
        return True
    if left[:5] != right[:5]:
        return False
    return len(left) < 8 or len(right) < 8 or left == right


def owns_last4(
    last4: str | None,
    body: str,
    *,
    direction: str | None,
    card: bool = False,
    card_charge: bool = False,
) -> bool:
    """Whether the bank's own words make ``last4`` the owner's own account or card.

    The owner's account said as such (``own_last4``: "from your A/c XX9556", on a
    credit "to your account XX1234"); or, on a card's own alert (``card``) when no
    other own account is named, "your … Card ending 9649" — and on its charge alert
    (``card_charge``) the card in its masked context ("Card no. XX8003"). Never an
    add-on / secondary card.
    """
    if not last4 or _ADD_ON_RE.search(body):
        return False
    own = own_last4(body, direction=direction)
    if own == last4:
        return True
    if own is not None:
        return False  # another own account is named: these digits are the other leg
    if card_charge and last4_in_body(last4, body) == last4:
        return True
    # The card said as the owner's on its own alert ("received towards your HDFC
    # Bank Credit Card ending 2210").
    return card and bool(
        re.search(
            rf"\byour\b[^.\n]{{0,40}}?\bcard\b{_LAST4_TAIL}(?:ending(?:\s+with)?\s*)?"
            rf"(?:[x*•][\s\-]*)*(?<!\d){last4}(?!\d)",
            body,
            re.IGNORECASE,
        )
    )


def reference_in_body(reference: str | None, body: str) -> str | None:
    """A payment reference the body states, fit to be a merge key, else ``None``.

    It strong-merges payments, so it must identify one: at least
    :data:`MIN_REFERENCE_DIGITS` digits (UPI RRNs, UTRs; never a 6-digit card
    authorisation code that repeats), standing on a token boundary, not masked,
    and not an account/card number.
    """
    if not reference:
        return None
    reference = normalize_text(reference).strip()
    if re.search(r"[x*•]", reference, re.IGNORECASE):
        return None
    if sum(char.isdigit() for char in reference) < MIN_REFERENCE_DIGITS:
        return None
    match = re.search(
        rf"(?<![A-Za-z0-9]){re.escape(reference)}(?![A-Za-z0-9])", body, re.IGNORECASE
    )
    if match is None:
        return None
    if _ACCOUNT_BEFORE_RE.search(body[max(0, match.start() - 24) : match.start()]):
        return None  # the account/card number, not a payment reference
    return reference


def _bounded_date(value: date | None, received_at: datetime | None) -> date | None:
    if value is None or received_at is None:
        return value
    if received_at.date() - DATE_WINDOW_BEFORE <= value <= received_at.date() + DATE_WINDOW_AFTER:
        return value
    return None


def _booking_type(extraction: EmailExtraction, kind: str, direction: str | None) -> str | None:
    if kind == "investment_confirmation":
        return "investment"
    if extraction.transaction_type:
        return extraction.transaction_type
    if direction == "debit":
        return "expense"
    if direction == "credit":
        return "refund" if kind == "card_alert" else "income"
    return None


def _attacker_spans(body: str, *names: str | None) -> list[tuple[int, int]]:
    """Sender-controlled text the model pointed out (payee/merchant) and remark cells.

    This is on top of what ``amounts.sender_spans`` finds from the email's own
    structure, which does not depend on the model at all.
    """
    spans = [(match.start(), match.end()) for match in _REMARK_RE.finditer(body)]
    for name in names:
        name = (name or "").strip()
        if len(name) >= 3:
            spans += [
                (match.start(), match.end())
                for match in re.finditer(re.escape(name), body, re.IGNORECASE)
            ]
    return spans


def type_conflicts(direction: str | None, booking_type: str | None) -> bool:
    if direction == "debit":
        return booking_type in ("income", "refund")
    if direction == "credit":
        return booking_type in ("expense", "investment")
    return False


def strip_safety(body: str) -> str:
    """The body without safety-boilerplate sentences."""
    return " ".join(
        sentence
        for sentence in _SENTENCE_RE.split(body or "")
        if not _SAFETY_SENTENCE_RE.search(sentence)
    )


def body_guard(body: str) -> str | None:
    """``otp_language`` / ``failure_language`` when the body itself says so.

    Run on the **raw** body: boilerplate stripping must not hide an OTP code.
    """
    body = normalize_text(body)
    if _OTP_CODE_RE.search(body):
        return OTP_LANGUAGE
    content = strip_safety(body)
    if _OTP_RE.search(content):
        return OTP_LANGUAGE
    if _FAILURE_RE.search(content):
        return FAILURE_LANGUAGE
    return None


# --- Wallet mail (#544) --------------------------------------------------------

_WALLET_PAID_RE = re.compile(
    r"\bpayment\b[^\n]{0,80}?\b(?:successful|successfully|approved|completed?)\b"
    r"|\bpaid\s+to\b",
    re.IGNORECASE,
)
_WALLET_MONEY_BACK_RE = re.compile(r"\brefund(?:ed)?\b|\bcash\s*-?\s*back\b", re.IGNORECASE)
_WALLET_CREDIT_VERB_RE = re.compile(
    r"\b(?:credited|added|refunded|received|deposited|transferred)\b", re.IGNORECASE
)
# Another instrument named in a payment mail: that instrument's own alert books it.
_OTHER_INSTRUMENT_RE = re.compile(
    r"\bUPI\b|\b(?:credit|debit)\s*card\b|\bcard\s+(?:ending|no\b|number)|\bbank\s+account\b"
    r"|\bnet\s*-?\s*banking\b|\bpay\s*later\b|\bEMI\b|\ba/c\b",
    re.IGNORECASE,
)


def says_wallet_balance(wallet: str, body: str) -> bool:
    """The body names the wallet's own balance ("your Amazon Pay balance")."""
    name = r"\s*".join(re.escape(word) for word in wallet.split())
    return bool(re.search(rf"\b{name}\s+(?:wallet\s+)?balance\b", body, re.IGNORECASE))


# Money loaded into the wallet (a top-up): the bank or card side books it as Moved.
_WALLET_LOAD_RE = re.compile(
    r"\badd(?:ed|ing)?\s+money\b|\btop\s*-?\s*up\b|\bload(?:ed|ing)?\s+money\b",
    re.IGNORECASE,
)
_ADDED_TO_RE = re.compile(r"\badded\s+to\s+your\b", re.IGNORECASE)


def wallet_flow(wallet: str, body: str) -> str | None:
    """``debit`` for a payment from the wallet, ``credit`` for money back into its
    balance, else ``None`` (pure; ``body`` is the model's view).

    A payment mail stays a payment even when it mentions a cashback to come; a
    top-up ("add money", "₹500 added to your Amazon Pay balance") is neither: the
    bank or card charge that funded it is the Transfer into the wallet.
    """
    balance = says_wallet_balance(wallet, body)
    money_back = bool(_WALLET_MONEY_BACK_RE.search(body))
    if _WALLET_LOAD_RE.search(body) or (balance and not money_back and _ADDED_TO_RE.search(body)):
        return None
    if _WALLET_PAID_RE.search(body):
        return "debit" if balance or not _OTHER_INSTRUMENT_RE.search(body) else None
    if balance and money_back and _WALLET_CREDIT_VERB_RE.search(body):
        return "credit"
    return None  # money back somewhere else (the card, the bank): not the wallet's


def _assess_wallet(
    extraction: EmailExtraction,
    *,
    wallet: str,
    body: str,
    raw_body: str,
    received_at: datetime | None,
    base: dict,
) -> Assessment | None:
    """A wallet's own payment or money-back mail on its wallet account, else ``None``."""
    direction = wallet_flow(wallet, body)
    if direction is None:
        return None
    reasons: list[str] = []
    if direction == "debit" and body_guard(raw_body) == FAILURE_LANGUAGE:
        reasons.append(FAILURE_LANGUAGE)
    written = extraction.amount or (
        extraction.receipt.order_total if extraction.receipt is not None else None
    )
    amount_minor = parse_amount_minor(written)
    amount_verified = amount_in_body(written, body)
    kind = extraction.kind if extraction.kind in MONEY_MOVING_KINDS else "bank_alert"
    proven = {
        **base,
        "kind": kind,
        "institution": wallet,
        "sender_trusted": True,
        "amount_minor": amount_minor if amount_verified else None,
        "amount_verified": amount_verified,
        "account_kind": "wallet",
        "reference_id": reference_in_body(extraction.reference_id, body),
        "occurred_on": _bounded_date(extraction.occurred_on, received_at),
        "direction": direction,
        "credit_proven": direction == "credit",
        "booking_type": "refund" if direction == "credit" else "expense",
        "confidence": extraction.confidence,
        "account_owned": True,
        "extras": {"wallet": wallet},
    }
    if amount_minor is None or amount_minor <= 0:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, NO_AMOUNT))
    if not amount_verified:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, AMOUNT_UNVERIFIED))
    if FAILURE_LANGUAGE in reasons:
        return Assessment(**proven, action=EVIDENCE, reasons=tuple(reasons))
    anchoring = anchor(body)
    if len(anchoring.figures) > 1:
        if amount_minor not in anchoring.transaction:
            reasons.append(AMOUNT_UNANCHORED)
        elif (anchoring.figures - {amount_minor}) - (anchoring.balance - set(anchoring.verbs)):
            reasons.append(AMOUNT_AMBIGUOUS)
    return Assessment(**proven, action=STAGE if reasons else BOOK, reasons=tuple(reasons))


def assess(
    extraction: EmailExtraction,
    *,
    body: str,
    dkim_domain: str | None,
    received_at: datetime | None,
    subject: str | None = None,
) -> Assessment:
    """Decide what one extraction may become. Pure; see the module docstring."""
    kind = extraction.kind
    klass = sender_class(dkim_domain)
    raw_body = body
    body = model_view(body, klass)  # verify against exactly what the model saw
    institution = institution_for_domain(dkim_domain)
    base = {"kind": kind, "sender_class": klass, "institution": institution}

    wallet = wallet_signer(dkim_domain)
    if wallet is not None and kind not in IGNORED_KINDS and kind != "promo":
        assessed = _assess_wallet(
            extraction,
            wallet=wallet,
            body=body,
            raw_body=raw_body,
            received_at=received_at,
            base=base,
        )
        if assessed is not None:
            return assessed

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

    guard = body_guard(raw_body)
    if guard == OTP_LANGUAGE:
        return Assessment(**base, action=IGNORE, reasons=(OTP_LANGUAGE,))
    if guard == FAILURE_LANGUAGE:
        reasons.append(FAILURE_LANGUAGE)

    amount_minor = parse_amount_minor(extraction.amount)
    amount_verified = amount_in_body(extraction.amount, body)
    trusted = klass == "bank" or (kind == "investment_confirmation" and klass == "investment")
    anchoring = anchor(body)
    # A platform confirmation cannot book alone (it must pair with a bank debit),
    # so it is exempt from anchoring and its direction is the model's.
    anchored_kind = kind != "investment_confirmation"
    verb_direction = anchoring.direction_of(amount_minor) if anchored_kind else None
    direction = verb_direction or extraction.direction
    # Money coming in may only book when the bank's own wording says so: a credit
    # verb outside the merchant / counterparty / remark text the sender controls.
    credit_proven = anchoring.credit_outside(
        amount_minor, _attacker_spans(body, extraction.merchant, extraction.counterparty)
    )
    balance_verified: bool | None = None
    balance_minor: int | None = None
    if extraction.available_balance:
        value = parse_amount_minor(extraction.available_balance)
        balance_verified = value is not None and value in anchoring.balance
        if balance_verified:
            balance_minor = value
    account_kind = {"card_alert": "credit_card", "bank_alert": "bank", "upi_alert": "bank"}.get(
        kind
    )
    booking_type = _booking_type(extraction, kind, direction)
    last4 = last4_in_body(extraction.account_last4, body)
    if last4 is None and anchored_kind:
        last4 = own_last4(body, direction=direction)  # digits the model missed
    if kind == "card_alert" and on_debit_card(body):
        # A debit card spends from a bank account: the alert is on that account, and
        # the card's digits never name it. Only digits the bank calls the owner's
        # account count; with none, the sender's one bank account is found later.
        account_kind = "bank"
        last4 = own_last4(body, direction=direction)
    if account_kind == "bank":
        # The mail kind says bank, but the account kind is what the bank says the
        # money moved on: a UPI payment with a RuPay credit card is on the card.
        card = own_card_last4(body, direction=direction)
        if card is not None and last4 in (None, card):
            last4, account_kind = card, "credit_card"
    reference = reference_in_body(extraction.reference_id, body)
    if reference and last4 and reference.endswith(last4):
        reference = None  # an account number posing as a reference
    extras: dict = {}
    toll = None
    # Only a debit, and never against the model's transfer / refund / income
    # (a FASTag recharge is money moved into the tag, not a toll).
    if (
        anchored_kind
        and klass == "bank"
        and direction == "debit"
        and extraction.transaction_type in (None, "expense")
    ):
        toll = fastag.read(
            body,
            amount_minor=amount_minor,
            stated_time=extraction.occurred_at_text,
            model_names=[extraction.merchant, extraction.place, extraction.counterparty],
        )
        if toll is None and extraction.transaction_type == "expense" and amount_verified:
            # The issuer's own FASTag alert, read as spending at a toll plaza.
            toll = fastag.read_cued(
                body,
                subject=subject,
                merchant=extraction.merchant,
                stated_time=extraction.occurred_at_text,
                model_names=[extraction.place, extraction.counterparty],
            )
    if toll is not None:
        # A FASTag toll: a charge by definition, from the tag's wallet unless the
        # alert names the bank account it was paid from (a bank-linked tag).
        direction, booking_type = "debit", "expense"
        if last4 is None:
            last4, account_kind = toll.last4, "wallet"
        occurred_on = _bounded_date(extraction.occurred_on, received_at)
        key = toll.key(occurred_on) or (f"{fastag.KEY_PREFIX}{reference}" if reference else None)
        extras = {
            "toll_vehicle": toll.vehicle,
            "toll_plaza": toll.plaza,
            "toll_key": key,
        }
    recharge = None
    if (
        toll is None
        and anchored_kind
        and klass == "bank"
        and last4 is None
        and verb_direction != "debit"
        and extraction.transaction_type in (None, "transfer", "income")
    ):
        # The issuer's "your FASTag was recharged" alert names no bank account:
        # the money arriving in the tag, the other side of the debit that paid.
        recharge = fastag.read_recharge(body, subject=subject)
    if recharge is not None:
        direction, booking_type = "credit", "transfer"
        last4, account_kind = recharge.last4, "wallet"
        extras = {"toll_vehicle": recharge.vehicle}
    wallet_alert = (toll is not None or recharge is not None) and account_kind == "wallet"
    # A debit card or a cash withdrawal is money leaving a bank account (cash is not
    # spending yet), so only a credit card's own charge counts.
    card_charge = (
        kind == "card_alert"
        and account_kind == "credit_card"
        and verb_direction == "debit"
        and not _NOT_A_CARD_CHARGE_RE.search(body)
    )
    if wallet_alert:
        owned = not _ADD_ON_RE.search(body)  # the tag the issuer charged or credited
    else:
        owned = (
            anchored_kind
            and account_kind in ("bank", "credit_card")
            and owns_last4(
                last4,
                body,
                direction=direction,
                card=account_kind == "credit_card",
                card_charge=card_charge,
            )
        )
    proven = {
        **base,
        "sender_trusted": trusted,
        "amount_minor": amount_minor if amount_verified else None,
        "amount_verified": amount_verified,
        "balance_minor": balance_minor,
        "balance_verified": balance_verified,
        "account_last4": last4,
        "account_kind": account_kind,
        "reference_id": reference,
        "occurred_on": _bounded_date(extraction.occurred_on, received_at),
        "direction": direction,
        "credit_proven": credit_proven,
        "booking_type": booking_type,
        "confidence": extraction.confidence,
        "account_owned": bool(owned and trusted),
        "account_tail": account_tail(body),
        "stated_time": stated_time(extraction.occurred_at_text, body) if anchored_kind else None,
        "sender_account_ok": bool(
            klass == "bank"
            and institution not in NON_BANK_INSTITUTIONS
            and (
                card_charge
                if account_kind == "credit_card"
                else account_kind == "bank" and not _CARD_BILL_RE.search(body)
            )
        ),
        "extras": extras,
    }

    if amount_minor is None or amount_minor <= 0:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, NO_AMOUNT))
    if not amount_verified:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, AMOUNT_UNVERIFIED))
    if not trusted:
        return Assessment(**proven, action=EVIDENCE, reasons=(*reasons, SENDER_UNTRUSTED))

    if anchored_kind and len(anchoring.figures) > 1:
        if amount_minor not in anchoring.transaction:
            reasons.append(AMOUNT_UNANCHORED)
        elif (anchoring.figures - {amount_minor}) - (anchoring.balance - set(anchoring.verbs)):
            # Every other figure must be explained by a balance / limit /
            # outstanding word, and none may be pointed at by a transaction
            # verb itself (that is a competing amount, not a balance).
            reasons.append(AMOUNT_AMBIGUOUS)
    if (
        anchored_kind
        and booking_type in ("income", "refund")
        and not credit_proven
        and TYPE_UNCLEAR not in reasons
    ):
        reasons.append(TYPE_UNCLEAR)
    if direction is None or booking_type is None:
        reasons.append(TYPE_UNCLEAR)
    elif (
        verb_direction and extraction.direction and verb_direction != extraction.direction
    ) or type_conflicts(direction, booking_type):
        reasons.append(TYPE_CONFLICT)
    # A debit verb proves the direction, not the type: a bank debit may be a
    # transfer, a card bill or an EMI. The model's doubt is set aside only when it
    # called the row spending AND the evidence is a spend by nature: a charge on
    # the card itself, or a toll.
    proven_spend = extraction.transaction_type == "expense" and (card_charge or toll is not None)
    if extraction.confidence < AUTO_BOOK_CONFIDENCE and not proven_spend:
        reasons.append(LOW_CONFIDENCE)
    if anchored_kind and last4 is None and not wallet_alert:
        reasons.append(NO_ACCOUNT)  # a tag named only by its issuer is still the tag
    return Assessment(**proven, action=STAGE if reasons else BOOK, reasons=tuple(reasons))


def summary_for(assessment: Assessment, merchant: str | None) -> str:
    """A header-style line for the evidence drawer, with no body text.

    ``"HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels"``. The amount appears
    only when it was proven. The merchant is shown as the model read it (a
    business name); the counterparty, which may be a person, never is.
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
