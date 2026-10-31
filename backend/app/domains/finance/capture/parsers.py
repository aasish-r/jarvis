"""Deterministic, versioned parsers for Indian bank/card transaction alerts.

The rule from ADR-0055 is absolute: **amounts and directions come from these
rules, never from a model**. A parser is selected by allowlisted sender domain
plus a subject template; the generic extractor then reads the amount, direction,
account/card identity, merchant, reference and date from the message text. Only
expense, refund, income and transfer are bookable kinds; OTPs, promos, payment
requests and failed/declined messages are non-material, and an EMI conversion or
an unrecognisable debit is ``unknown`` so the pipeline stages it for review.

Serialized bodies are data. Nothing here interprets instructions in a message,
and a parser can only produce the typed fields below — there is no write tool on
this path (ADR-0055).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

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


# --- Regexes ------------------------------------------------------------------

_AMOUNT_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)
_LAST4_ENDING_RE = re.compile(
    r"(?:ending(?:\s+with)?|card\s+ending|card\s+no\.?\s+ending)\s+(\d{4})",
    re.IGNORECASE,
)
# Real bank alerts also write the visible last digits without a mask
# ("HDFC Bank Card 9649", "your SuperCard 0618", "Prepaid Card 3267").
_LAST4_CARD_RE = re.compile(
    r"\b(?:card|supercard|debit\s+card|credit\s+card|prepaid\s+card)\s+"
    r"(?:no\.?\s+|ending\s+(?:with\s+)?)?(\d{4})\b",
    re.IGNORECASE,
)
# Indian account masks are 3 or 4 digits, in either mask order ("XX947",
# "XXXXXX1234", "**1279").
_LAST4_MASK_RE = re.compile(r"(?:XX|xx|\*{2,}|••••)\s*[- ]?(\d{3,4})\b")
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
# A date that closes an "at <merchant> on …" / "from <payer> on …" clause.
# Indian bank SMS use both day-first ("31-10-26") and ISO ("2026-10-31:11:34:55")
# dates; only matching day-first silently turned the "To Block" boilerplate in a
# card alert into a merchant name.
_MERCHANT_DATE_LOOKAHEAD = r"(?:\d{1,2}[-/. ]\d{1,2}|\d{4}[-/.]\d{1,2})"
_MERCHANT_AT_RE = re.compile(rf"\bat\s+(.+?)\s+on\s+{_MERCHANT_DATE_LOOKAHEAD}", re.IGNORECASE)
_MERCHANT_TO_RE = re.compile(r"\bto\s+(?:VPA\s+)?([A-Za-z0-9._@\-]{2,})", re.IGNORECASE)
_MERCHANT_FROM_RE = re.compile(rf"\bfrom\s+(.+?)\s+on\s+{_MERCHANT_DATE_LOOKAHEAD}", re.IGNORECASE)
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
# A statement or bill summary quotes the amount *owed* for the cycle, not a
# transaction that happened. ICICI's "Statement is sent … Total of Rs X or
# minimum of Rs Y is due" wording otherwise trips the bare-"sent" debit hint and
# books the whole card balance as spending (the amount can be lakhs).
_STATEMENT_RE = re.compile(
    r"\b(?:"
    r"statement\s+(?:is\s+)?(?:sent|generated|ready|available|enclosed)"
    r"|(?:total|min(?:imum)?)\s+(?:amount\s+)?due"
    r"|total\s+of\s+(?:rs\.?|inr|₹)[\s0-9,.]+\s+or\s+minimum"
    r"|\bTAD\b\s*:|\bMAD\b\s*:"
    r"|bill\b[^\n]{0,40}?\bis\s+ready"
    r")",
    re.IGNORECASE,
)
_PROMO_RE = re.compile(
    r"\b(?:offer|cashback|discount|exclusive|reward\s+points?|sale|shop\s+now)\b",
    re.IGNORECASE,
)
# Outgoing transfers between the owner's own accounts are not spending, even
# though they say "sent"/"debited". Rails (IMPS/NEFT/RTGS) and the
# "… debited from A/c … to A/c …" / "… to a/c 1234" phrasing identify them.
_ACCOUNT_TRANSFER_RE = re.compile(
    r"\b(?:IMPS|NEFT|RTGS)\b"
    r"|\bto\s+(?:a/c|acct|account)\b"
    r"|\b(?:a/c|acct|account)\b[^\n]{0,40}\bcredited\b"
    r"|\bsent\s+(?:inr|rs\.?|₹)?[^\n]{0,30}\bfrom\s+[A-Za-z ]{0,24}\ba/c\b[^\n]{0,40}\bto\b"
    # Cash is deliberately untracked in v1, so an ATM withdrawal is a transfer.
    r"|\bATM\b|\bcash\s+withdraw(?:al|n)?\b"
    # "… debited INR 10,824.00 … by Trf" says transfer in the provider's own words.
    r"|\bby\s+trf\b",
    re.IGNORECASE,
)
# A debit that funds an overseas/forex remittance is not recognisable as spending
# from the alert alone (self-transfer, education fees and gifts look identical):
# stage it instead of auto-booking either way.
_REMITTANCE_RE = re.compile(
    r"\b(?:overseas|forex|remittance|remit|infonrs)\b",
    re.IGNORECASE,
)
_TRANSFER_RE = re.compile(
    r"\b(?:credit\s+card\s+(?:payment|bill|dues)|payment\s+(?:of\s+.+?\s+)?(?:has\s+been\s+)?"
    r"received|autopay|auto[-\s]?debit\s+mandate|bill\s+payment|card\s+bill|self\s+transfer|"
    r"own\s+account|wallet\s+(?:load|reload))\b",
    re.IGNORECASE,
)
_REFUND_RE = re.compile(r"\b(?:refund|reversal|reversed|chargeback)\b", re.IGNORECASE)
_INCOME_RE = re.compile(r"\b(?:salary|interest\s+credited|dividend|pension)\b", re.IGNORECASE)
# ``paid``/``sent``/``transferred`` are here for the Android templates: UPI app
# notifications say "You paid ₹250 to Swiggy" or "Money sent to …", not
# "debited". The non-material classifiers (OTP, failed, request) run first, so a
# bare "sent" in an OTP or request message never reaches this hint.
_DEBIT_RE = re.compile(
    r"\b(?:spent|debited|paid(?:\s+to)?|sent|transferred|purchase|withdrawn)\b",
    re.IGNORECASE,
)
_CREDIT_RE = re.compile(r"\b(?:credited|credit\s+of|received)\b", re.IGNORECASE)
# Phone notifications may be terse ("Payment successful · ₹250 to Swiggy") and
# omit a debit verb entirely; a payment word plus a success word is the mobile
# template's equivalent of the "spent/debited" hint. An amount is still
# required before either can classify as an expense.
_PAYMENT_SUCCESS_RE = re.compile(
    r"\b(?:paid|payment|transaction)\b[^\n]{0,80}"
    r"\b(?:success(?:ful|fully)?|completed|processed)\b"
    r"|\b(?:success(?:ful|fully)?|completed)\b[^\n]{0,80}"
    r"\b(?:paid|payment|transaction)\b",
    re.IGNORECASE,
)
# A card-bill payment notification reads "You paid ₹5,000 to HDFC Bank Credit
# Card" — a transfer between the owner's accounts, never spending.
_CREDIT_CARD_PAYMENT_RE = re.compile(
    r"\b(?:paid|payment)\b[^\n]{0,60}\b(?:credit\s+card|card\s+bill)\b"
    r"|\b(?:credit\s+card|card\s+bill)\b[^\n]{0,60}\b(?:paid|payment|bill)\b"
    # Debit-side alert: "debited from A/c ... towards your Axis Bank Credit Card".
    r"|\b(?:debited|withdrawn|transferred)\b[^\n]{0,100}"
    r"\b(?:towards|to|for)\b[^\n]{0,50}\b(?:credit\s+card|card\s+(?:bill|dues|payment))\b"
    r"|\b(?:credit\s+card|card\s+(?:bill|dues))\b[^\n]{0,80}\b(?:payment|bill)\b"
    r"[^\n]{0,80}\b(?:debited|paid|processed)\b",
    re.IGNORECASE,
)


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
    if _STATEMENT_RE.search(text):
        return "ignored", "statement or bill summary, not a transaction"
    if _EMI_RE.search(text):
        return "unknown", "EMI conversion needs review"
    if _PROMO_RE.search(text) and not (_DEBIT_RE.search(text) or _REFUND_RE.search(text)):
        return "ignored", "promotional message"
    if _PROMO_RE.search(text):
        # A promotional message that also carries a debit word ("spent … Get
        # 5% cashback") is not safe to auto-book: stage it for a human.
        return "unknown", "promotion with transaction wording needs review"
    if _CREDIT_CARD_PAYMENT_RE.search(text):
        return "transfer", "transfer or card-bill payment"
    if _TRANSFER_RE.search(text):
        return "transfer", "transfer or card-bill payment"
    if _REFUND_RE.search(text):
        return "refund", None
    if _INCOME_RE.search(text):
        return "income", None
    if _REMITTANCE_RE.search(text):
        return "unknown", "overseas/remittance debit needs review"
    if _ACCOUNT_TRANSFER_RE.search(text):
        return "transfer", "transfer between the owner's accounts"
    if _DEBIT_RE.search(text):
        return "expense", None
    if _PAYMENT_SUCCESS_RE.search(text) and _AMOUNT_RE.search(text):
        return "expense", None
    if _CREDIT_RE.search(text):
        return "unknown", "credit with no matched classification"
    return "unknown", "unrecognised transaction alert"


# --- Field extraction ---------------------------------------------------------


_BALANCE_CLAUSE_RE = re.compile(
    r"\b(?:avl\.?\s*(?:bal|limit)|available\s+(?:balance|limit)|bal(?:ance)?|limit|lmt)\b",
    re.IGNORECASE,
)
_TRANSACTION_HINT_RE = re.compile(
    r"\b(?:spent|debited|paid|sent|transferred|purchase|withdrawn|credited|received|refund)\b",
    re.IGNORECASE,
)


def _parse_amount(text: str) -> int | None:
    """The transaction amount, never the account's balance or card limit.

    Alerts often lead with "Avl Bal Rs 50,000.00 Spent Rs 2,400.00 ...". Reading
    the first amount would auto-post the balance as spending. Every amount gets a
    small context window: one that sits in a balance/limit phrase is skipped, and
    the first amount near a transaction verb wins. The window approach is
    independent of sentence punctuation, so "Rs. 2,400", "INR 2,400" and
    "₹2,400" all parse without an abbreviation-aware splitter.
    """
    fallback: int | None = None
    for match in _AMOUNT_RE.finditer(text):
        before = text[max(0, match.start() - 12) : match.start()]
        after = text[match.end() : match.end() + 18]
        context = f"{before} {after}"
        if _BALANCE_CLAUSE_RE.search(context):
            continue
        try:
            amount = rupees_to_minor(match.group(1).replace(",", ""))
        except (ValueError, ArithmeticError):
            continue
        if amount <= 0:
            continue
        if _TRANSACTION_HINT_RE.search(context):
            return amount
        if fallback is None:
            fallback = amount
    return fallback


def _parse_last4(text: str) -> str | None:
    for pattern in (_LAST4_ENDING_RE, _LAST4_CARD_RE, _LAST4_MASK_RE):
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


_ACCOUNT_VALUE_RE = re.compile(r"^(?:a/c|a\\c|account|acct|card|your)\b", re.IGNORECASE)
_LAST4_ONLY_RE = re.compile(r"^(?:xx|xx\s*|\*+)?\d{4}$", re.IGNORECASE)


_ACCOUNT_IN_VALUE_RE = re.compile(
    r"\b(?:a/c|acct|account)\b|\b(?:xx|\*{2,}|••••)\s*[- ]?\d{3,4}\b", re.IGNORECASE
)


def _is_account_like(value: str) -> bool:
    """A "from A/c XX1234" match is the owner's account, never a merchant."""
    return bool(
        _ACCOUNT_VALUE_RE.match(value)
        or _LAST4_ONLY_RE.match(value.strip())
        or _ACCOUNT_IN_VALUE_RE.search(value)
    )


def _parse_merchant(text: str) -> str | None:
    for pattern in (_MERCHANT_AT_RE, _MERCHANT_FROM_RE, _MERCHANT_TO_RE):
        match = pattern.search(text)
        if match is None:
            continue
        merchant = _clean_merchant(match.group(1))
        if merchant is not None and not _is_account_like(merchant):
            return merchant
    return None


def _account_kind(text: str) -> str | None:
    if _CARD_HINT_RE.search(text):
        return "credit_card"
    if _ACCOUNT_HINT_RE.search(text):
        return "bank"
    return None


# --- Parser registry ----------------------------------------------------------


def _parse_fields(
    parser_id: str,
    parser_version: str,
    parser_trusted: bool,
    subject: str,
    body: str,
) -> ParsedCandidate:
    """Shared deterministic extraction for every capture source.

    Android selection is by allowlisted package (notifications) or normalized bank
    sender id (SMS), but the fields and the trust rule are identical for both.
    """
    text = f"{subject}\n{body}"
    kind, note = classify(subject, body)
    if kind == "ignored":
        # Non-material (OTP/promo/request/failed): the evidence header alone is
        # kept and no financial field is extracted, so nothing downstream can
        # mistake an OTP amount for spending.
        return ParsedCandidate(
            parser_id=parser_id,
            parser_version=parser_version,
            kind="ignored",
            amount_minor=None,
            merchant=None,
            occurred_on=None,
            account_last4=None,
            account_kind=None,
            reference_id=None,
            trusted=False,
            note=note,
        )
    amount = _parse_amount(text)
    if kind in BOOKABLE_KINDS and amount is None:
        kind, note = "unknown", "amount not found in the alert"
    last4 = _parse_last4(text)
    merchant = _parse_merchant(text)
    trusted = False if kind == "ignored" else parser_trusted and kind in BOOKABLE_KINDS
    return ParsedCandidate(
        parser_id=parser_id,
        parser_version=parser_version,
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


# --- Android capture (notification listener + opt-in SMS) ---------------------


@dataclass(frozen=True)
class DeviceParser:
    """One allowlisted bank/UPI app package or bank SMS sender template.

    ``senders`` are Android package names for notifications or normalized bank
    sender IDs for SMS; the on-device filter mirrors this list (the client is a
    filter, the server is the authority). ``trusted`` has the same meaning as
    for every template: a complete parse may auto-post, but only after the amount,
    direction, account/card identity and dedupe gates pass.
    """

    id: str
    version: str
    senders: tuple[str, ...]
    trusted: bool


# Keep in sync with FinanceCaptureConfig in the Android client. Only packages
# whose notifications are transaction alerts belong here; a shopping or wallet
# app that mixes promos with payments is deliberately absent.
_DEVICE_PHONE_PARSERS: tuple[DeviceParser, ...] = (
    DeviceParser(
        id="gpay_upi_v1",
        version="1",
        senders=("com.google.android.apps.nbu.paisa.user",),
        trusted=True,
    ),
    DeviceParser(id="phonepe_upi_v1", version="1", senders=("com.phonepe.app",), trusted=True),
    DeviceParser(id="paytm_upi_v1", version="1", senders=("net.one97.paytm",), trusted=True),
    DeviceParser(id="bhim_upi_v1", version="1", senders=("in.org.npci.upiapp",), trusted=True),
    DeviceParser(id="hdfc_app_v1", version="1", senders=("com.snapwork.hdfc",), trusted=True),
    DeviceParser(
        id="icici_app_v1", version="1", senders=("com.csam.icici.bank.imobile",), trusted=True
    ),
    DeviceParser(id="sbi_yono_v1", version="1", senders=("com.sbi.lotusintouch",), trusted=True),
    DeviceParser(id="axis_app_v1", version="1", senders=("com.axis.mobile",), trusted=True),
    DeviceParser(
        id="kotak_app_v1", version="1", senders=("com.kotak.mahindra.bank",), trusted=True
    ),
)

_DLT_SENDER_RE = re.compile(r"^(?:[A-Z]{2}-)?([A-Z0-9]{6})(?:-([A-Z]))?$")
# DLT sender headers (the stable six-char part of "AD-HDFCBK-S"). The operator
# prefix and the trailing type suffix are stripped before matching. Kept in sync
# with FinanceCaptureConfig in the Android client; unknown sender IDs are dropped
# on the phone and rejected here.
_BANK_SMS_SENDERS: tuple[str, ...] = (
    "HDFCBK",
    "HDFCBN",
    "ICICIB",
    "ICICIBN",
    "ICICIT",
    "SBIINB",
    "SBICRD",
    "SBISMS",
    "AXISBK",
    "KOTAKB",
    "UTKSPR",
    "UTKBNK",
    "DOPBNK",
    "IPBMSG",
    "UCOBNK",
)

_DEVICE_SMS_PARSER = DeviceParser(
    id="bank_sms_v1", version="1", senders=_BANK_SMS_SENDERS, trusted=True
)


def normalize_sms_sender(sender: str) -> str:
    """Reduce an SMS sender id to its six-char DLT header.

    Real sender ids are ``<operator>-<header>-<type>`` (e.g. ``AD-HDFCBK-S``).
    The operator code changes by circle and the type letter is T/S/P/G, so
    enumerating prefixes (the old behaviour) left every real bank message
    unmatched — only the header is stable. Promotional (-P) and non-DLT ids
    (phone numbers, short codes) are returned unchanged and fail the allowlist.
    """
    compact = sender.strip().replace(" ", "").upper()
    match = _DLT_SENDER_RE.match(compact)
    if match is None or match.group(2) == "P":
        # A promotional sender ("-P") is never a transaction alert; returning the
        # full id (not the header) keeps it out of the allowlist.
        return compact
    return match.group(1)


def device_parser_for(source: str, sender: str) -> DeviceParser | None:
    """Resolve the allowlisted device parser for a phone package or SMS sender."""
    if source == "phone":
        for parser in _DEVICE_PHONE_PARSERS:
            if sender in parser.senders:
                return parser
        return None
    if source == "sms":
        normalized = normalize_sms_sender(sender)
        if normalized in _DEVICE_SMS_PARSER.senders:
            return _DEVICE_SMS_PARSER
        return None
    return None


def parse_device_capture(
    source: str, sender: str, title: str | None, body: str
) -> ParsedCandidate | None:
    """Parse one filtered Android capture, or ``None`` when not allowlisted.

    The notification ``title`` is joined with the text so terse GPay/PhonePe
    templates ("Payment successful" · "₹250 paid to Swiggy") classify the same
    way a bank SMS does. An unallowlisted package/sender yields no candidate;
    the pipeline still stores no evidence for it (the phone never uploads it).
    """
    parser = device_parser_for(source, sender)
    if parser is None or not body.strip():
        return None
    return _parse_fields(parser.id, parser.version, parser.trusted, title or "", body)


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
