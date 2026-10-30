"""Deterministic, versioned parsers for Indian bank/card transaction alerts.

The rule from ADR-0055 is absolute: **amounts and directions come from these
rules, never from a model**. A parser is selected by allowlisted sender domain
plus a subject template; the generic extractor then reads the amount, direction,
account/card identity, merchant, reference and date from the message text. Only
expense, refund, income and transfer are bookable kinds; OTPs, promos, payment
requests and failed/declined messages are non-material, and an EMI conversion or
an unrecognisable debit is ``unknown`` so the pipeline stages it for review.

Serialized bodies are data. Nothing here interprets instructions in an email,
and a parser can only produce the typed fields below — there is no write tool on
this path (ADR-0055).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from app.domains.finance.capture.mail_client import FetchedEmail
from app.domains.finance.money import rupees_to_minor

# Bookable kinds. ``ignored`` is not a candidate kind: the pipeline stores the
# source record for audit and never creates a candidate. ``unknown`` is staged.
BOOKABLE_KINDS = ("expense", "refund", "income", "transfer")

# The candidate direction a bookable kind maps to.
DIRECTIONS = {
    "expense": "expense",
    "refund": "refund",
    "income": "income",
    "transfer": "transfer",
}


@dataclass(frozen=True)
class ParsedCandidate:
    """The typed result of one deterministic parse."""

    parser_id: str
    parser_version: str
    kind: str  # expense | refund | income | transfer | unknown | ignored
    amount_minor: int | None
    merchant: str | None
    occurred_on: date | None
    account_last4: str | None
    account_kind: str | None  # bank | credit_card | None
    reference_id: str | None
    trusted: bool
    note: str | None = None


@dataclass(frozen=True)
class EmailParser:
    """One allowlisted sender/template pair.

    ``trusted`` means the template is specific enough for the pipeline to
    auto-post a complete parse; it still gates on amount + direction + account
    identity + a strong dedupe result.
    """

    id: str
    version: str
    sender_domains: tuple[str, ...]
    subject_pattern: re.Pattern[str] | None
    trusted: bool


# --- Regexes ------------------------------------------------------------------

_AMOUNT_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)
_LAST4_ENDING_RE = re.compile(
    r"(?:ending(?:\s+with)?|card\s+ending|card\s+no\.?\s+ending)\s+(\d{4})",
    re.IGNORECASE,
)
_LAST4_MASK_RE = re.compile(r"(?:XX|xx|\*{2,}|••••)\s*[- ]?(\d{4})")
_DATE_DMY_RE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b")
_DATE_DMONTH_RE = re.compile(
    r"\b(\d{1,2})[\s-]+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s,-]+(\d{4})\b",
    re.IGNORECASE,
)
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_REFERENCE_RE = re.compile(
    r"(?:UPI\s*Ref(?:erence)?\s*(?:No\.?)?|Ref(?:erence)?\s*No\.?|RRN|UTR)\s*[:\-]?\s*([A-Za-z0-9]{6,})",
    re.IGNORECASE,
)
_MERCHANT_AT_RE = re.compile(r"\bat\s+(.+?)\s+on\s+\d{1,2}[-/. ]", re.IGNORECASE)
_MERCHANT_TO_RE = re.compile(r"\bto\s+(?:VPA\s+)?([A-Za-z0-9._@\-]{2,})", re.IGNORECASE)
_MERCHANT_FROM_RE = re.compile(r"\bfrom\s+(.+?)\s+on\s+\d{1,2}[-/. ]", re.IGNORECASE)
_CARD_HINT_RE = re.compile(r"credit\s+card|card\s+(?:ending|no)|card\s+xx", re.IGNORECASE)
_ACCOUNT_HINT_RE = re.compile(r"\ba/c\b|account", re.IGNORECASE)

# Classification signals, strongest first. A message is never booked as spending
# just because it contains an amount.
_OTP_RE = re.compile(r"\b(?:otp|one[-\s]?time\s+password|verification\s+code)\b", re.IGNORECASE)
_FAILED_RE = re.compile(
    r"\b(?:declined|failed|unsuccessful|not\s+processed|insufficient\s+(?:funds|limit))\b",
    re.IGNORECASE,
)
_REQUEST_RE = re.compile(
    r"\b(?:payment\s+request|collect\s+request|has\s+requested|requested\s+(?:rs|inr|₹))\b",
    re.IGNORECASE,
)
_EMI_RE = re.compile(r"\b(?:emi|equated\s+monthly|converted\s+to\s+emi)\b", re.IGNORECASE)
_PROMO_RE = re.compile(
    r"\b(?:offer|cashback|discount|exclusive|reward\s+points?|sale|shop\s+now)\b",
    re.IGNORECASE,
)
_TRANSFER_RE = re.compile(
    r"\b(?:credit\s+card\s+payment|payment\s+(?:of\s+.+?\s+)?(?:has\s+been\s+)?received|"
    r"autopay|auto[-\s]?debit\s+mandate|bill\s+payment|self\s+transfer|own\s+account|"
    r"wallet\s+(?:load|reload))\b",
    re.IGNORECASE,
)
_REFUND_RE = re.compile(r"\b(?:refund|reversal|reversed|chargeback)\b", re.IGNORECASE)
_INCOME_RE = re.compile(r"\b(?:salary|interest\s+credited|dividend|pension)\b", re.IGNORECASE)
_DEBIT_RE = re.compile(r"\b(?:spent|debited|paid\s+to|purchase|withdrawn)\b", re.IGNORECASE)
_CREDIT_RE = re.compile(r"\b(?:credited|credit\s+of|received)\b", re.IGNORECASE)


def classify(subject: str, body: str) -> tuple[str, str | None]:
    """Classify a message into a bookable kind, ``unknown``, or ``ignored``.

    Returns ``(kind, note)``. The order is the policy: non-material messages
    win over transaction wording, transfers/refunds/income win over the generic
    debit/credit catch-alls, and anything unrecognised is ``unknown`` (staged,
    never booked).
    """
    text = f"{subject}\n{body}"
    if _OTP_RE.search(text):
        return "ignored", "OTP message — never an expense"
    if _FAILED_RE.search(text):
        return "ignored", "failed or declined transaction"
    if _REQUEST_RE.search(text):
        return "ignored", "payment request, not a payment"
    if _EMI_RE.search(text):
        return "unknown", "EMI conversion needs review"
    if _PROMO_RE.search(text) and not (_DEBIT_RE.search(text) or _REFUND_RE.search(text)):
        return "ignored", "promotional message"
    if _TRANSFER_RE.search(text):
        return "transfer", "transfer or card-bill payment"
    if _REFUND_RE.search(text):
        return "refund", None
    if _INCOME_RE.search(text):
        return "income", None
    if _DEBIT_RE.search(text):
        return "expense", None
    if _CREDIT_RE.search(text):
        return "unknown", "credit with no matched classification"
    return "unknown", "unrecognised transaction alert"


# --- Field extraction ---------------------------------------------------------


def _parse_amount(text: str) -> int | None:
    match = _AMOUNT_RE.search(text)
    if match is None:
        return None
    try:
        amount = rupees_to_minor(match.group(1).replace(",", ""))
    except (ValueError, ArithmeticError):
        return None
    return amount if amount > 0 else None


def _parse_last4(text: str) -> str | None:
    for pattern in (_LAST4_ENDING_RE, _LAST4_MASK_RE):
        match = pattern.search(text)
        if match is not None:
            return match.group(1)
    return None


def _parse_date(text: str) -> date | None:
    match = _DATE_DMY_RE.search(text)
    if match is not None:
        day, month, year = (int(part) for part in match.groups())
        if year < 100:
            year += 2000 if year < 70 else 1900
        try:
            return date(year, month, day)
        except ValueError:
            pass
    match = _DATE_DMONTH_RE.search(text)
    if match is not None:
        day = int(match.group(1))
        month = _MONTHS.get(match.group(2).lower())
        if month is not None:
            try:
                return date(int(match.group(3)), month, day)
            except ValueError:
                pass
    return None


def _parse_reference(text: str) -> str | None:
    match = _REFERENCE_RE.search(text)
    return match.group(1) if match is not None else None


def _clean_merchant(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().strip("\"'“”‘’.,;:-")
    cleaned = re.sub(r"\s+", " ", cleaned)
    # A trailing clause can leak in when the template is loose.
    for suffix in (" on", " for", " towards", " via", " using"):
        if cleaned.lower().endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    if not cleaned or len(cleaned) < 2:
        return None
    return cleaned[:200]


def _parse_merchant(text: str) -> str | None:
    for pattern in (_MERCHANT_AT_RE, _MERCHANT_FROM_RE):
        match = pattern.search(text)
        if match is not None:
            return _clean_merchant(match.group(1))
    match = _MERCHANT_TO_RE.search(text)
    if match is not None:
        return _clean_merchant(match.group(1))
    return None


def _account_kind(text: str) -> str | None:
    if _CARD_HINT_RE.search(text):
        return "credit_card"
    if _ACCOUNT_HINT_RE.search(text):
        return "bank"
    return None


# --- Parser registry ----------------------------------------------------------


def _parse_with(parser: EmailParser, email: FetchedEmail) -> ParsedCandidate:
    text = f"{email.subject}\n{email.body_text}"
    kind, note = classify(email.subject, email.body_text)
    amount = _parse_amount(text)
    if kind in BOOKABLE_KINDS and amount is None:
        kind, note = "unknown", "amount not found in the alert"
    last4 = _parse_last4(text)
    merchant = _parse_merchant(text)
    trusted = False if kind == "ignored" else parser.trusted and kind in BOOKABLE_KINDS
    return ParsedCandidate(
        parser_id=parser.id,
        parser_version=parser.version,
        kind=kind,
        amount_minor=amount,
        merchant=merchant,
        occurred_on=_parse_date(text),
        account_last4=last4,
        account_kind=_account_kind(text),
        reference_id=_parse_reference(text),
        trusted=trusted,
        note=note,
    )


_PARSERS: tuple[EmailParser, ...] = (
    EmailParser(
        id="hdfc_card_v1",
        version="1",
        sender_domains=("hdfcbank.net", "hdfcbank.com"),
        subject_pattern=re.compile(
            r"transaction\s+alert|spent\s+on\s+your|payment\s+received|refund", re.IGNORECASE
        ),
        trusted=True,
    ),
    EmailParser(
        id="icici_card_v1",
        version="1",
        sender_domains=("icicibank.com",),
        subject_pattern=re.compile(
            r"credit\s+card|transaction\s+alert|spent|payment|refund", re.IGNORECASE
        ),
        trusted=True,
    ),
    EmailParser(
        id="sbi_account_v1",
        version="1",
        sender_domains=("sbi.co.in", "onlinesbi.sbi", "sbi.bank.in"),
        subject_pattern=re.compile(r"debit|credit|transaction|upi|salary", re.IGNORECASE),
        trusted=True,
    ),
    EmailParser(
        id="axis_card_v1",
        version="1",
        sender_domains=("axisbank.com",),
        subject_pattern=re.compile(
            r"credit\s+card|transaction\s+alert|spent|payment|refund", re.IGNORECASE
        ),
        trusted=True,
    ),
    EmailParser(
        id="kotak_account_v1",
        version="1",
        sender_domains=("kotak.com", "kotakbank.com"),
        subject_pattern=re.compile(r"account|transaction|credited|salary|payment", re.IGNORECASE),
        trusted=True,
    ),
)

REGISTRY_VERSION = "2026-10-31"


def _sender_matches(parser: EmailParser, sender: str) -> bool:
    lowered = sender.lower()
    return any(domain in lowered for domain in parser.sender_domains)


def parse_email(email: FetchedEmail) -> ParsedCandidate | None:
    """Pick the first allowlisted parser whose sender and subject match.

    ``None`` means the message is not a recognised transaction alert; the
    pipeline still keeps its source record for audit but produces no candidate.
    """
    for parser in _PARSERS:
        if not _sender_matches(parser, email.sender):
            continue
        if parser.subject_pattern is not None and not parser.subject_pattern.search(email.subject):
            continue
        return _parse_with(parser, email)
    return None


# --- Suggested Head (deterministic; no model on the ingestion path) ------------

_HEAD_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Fuel", ("petrol", "fuel", "indian oil", "iocl", "hpcl", "bpcl", "shell", "hp ")),
    (
        "Groceries",
        ("bigbasket", "blinkit", "zepto", "dmart", "grofers", "instamart", "grocery"),
    ),
    (
        "Dining",
        ("swiggy", "zomato", "restaurant", "cafe", "café", "toit", "blue tokai", "eatery"),
    ),
    ("Rent", ("rent", "landlord")),
    (
        "Utilities",
        (
            "electricity",
            "tatapower",
            "tata power",
            "bescom",
            "bses",
            "adb",
            "broadband",
            "airtel",
            "jio",
            "act fibernet",
            "gas bill",
            "water bill",
        ),
    ),
    ("Shopping", ("amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa")),
    (
        "Subscriptions",
        ("netflix", "spotify", "prime video", "hotstar", "icloud", "google one", "youtube premium"),
    ),
    ("Car service", ("car service", "service centre", "servicing", "garage")),
)


def suggest_head_name(merchant: str | None) -> str | None:
    """Map a merchant descriptor to an existing Head name, or ``None``.

    Deterministic on purpose: the ingestion path may suggest, never invent
    financial facts, and there is no model call here. ``None`` means the
    candidate lands in the review strip as "Not sorted yet".
    """
    if not merchant:
        return None
    lowered = merchant.lower()
    for head_name, keywords in _HEAD_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return head_name
    return None


def normalize_merchant(merchant: str | None) -> str:
    """Matching key for merchant comparison across duplicate evidence."""
    if not merchant:
        return ""
    lowered = merchant.lower()
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()
