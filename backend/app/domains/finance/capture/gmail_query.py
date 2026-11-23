"""The Gmail search Jarvis composes for finance evidence (ADR-0055 Addendum #4).

There is no label contract: the owner creates no filter. Jarvis asks Gmail for
mail inside the import window that is either *from* a curated bank / merchant /
investment sender or carries finance keywords. The allowlist here only decides
what is worth *reading*; it never decides what is trusted. Booking trust comes
from the DKIM-authenticated domain stored on the evidence (#354), so a spoofed
look-alike costs nothing but a stored row.

Mail older than the broad six-month window (out to 24 months) is read from
the bank / card sender group only; trust still comes from DKIM (``trust.py``) at
processing, never from this query.

Pure and deterministic so the query shape is unit-tested.
"""

from __future__ import annotations

from datetime import date

# Sender fragments Gmail's ``from:`` operator matches against the address and
# display name (``from:swiggy`` matches ``no-reply@swiggy.in``).
SENDER_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "banks_cards": (
        "hdfcbank.net",
        "hdfcbank.com",
        "icicibank.com",
        "axisbank.com",
        "sbi.co.in",
        "kotak.com",
        "utkarshbank.com",
        "indiapost.gov.in",
        "ippbonline.com",
        "idfcfirstbank.com",
        "yesbank.in",
        "aubank.in",
        "federalbank.co.in",
        "onecard",
        "sbicard.com",
        "americanexpress",
        # Brand-bare tokens: ``from:`` matches whole tokens, so ``bank.in`` and
        # sub-brands (alerts.hdfcbank.bank.in) need their own entries.
        "bank.in",
        "hdfcbank",
        "icicibank",
        "axisbank",
        "kotak",
        "sbi",
        "idfcfirstbank",
        "yesbank",
        "indusind",
        "rblbank",
        "hsbc",
        "sc.com",
        "bankofbaroda",
        "pnb",
        "canarabank",
        "unionbank",
        "aubank",
        "federalbank",
        "utkarsh",
        "sbicard",
    ),
    "payments_wallets": (
        "paytm",
        "phonepe",
        "cred",
        "mobikwik",
        # Whole-token match: ``amazon.in`` does not match ``amazonpay.in``.
        "amazonpay",
    ),
    "merchants": (
        "swiggy",
        "zomato",
        "zepto",
        "blinkit",
        "bigbasket",
        "amazon.in",
        "flipkart",
        "uber",
        "olacabs",
        "rapido",
        "agoda",
        "booking.com",
        "makemytrip",
        "goibibo",
        "irctc",
        "indigo",
        "airindia",
        "bookmyshow",
        "myntra",
        "nykaa",
        "apple",
        "google payments",
        "netflix",
        "spotify",
        "airtel",
        "jio",
    ),
    "investments": (
        "zerodha",
        "groww",
        "vested",
        "indmoney",
        "kfintech",
        "camsonline",
        "nsdl",
        "cdsl",
        "npscra",
        "mfcentral",
        "icicidirect",
        "upstox",
        "coin by zerodha",
        "cdslstatement",
        "kuvera",
        "paytmmoney",
        "angelone",
        "dhan",
        "protean",
    ),
}

# Subject/body terms that mark a money event. Multi-word entries are quoted.
FINANCE_KEYWORDS: tuple[str, ...] = (
    "debited",
    "credited",
    "transaction alert",
    "spent",
    "payment received",
    "receipt",
    "invoice",
    "order confirmed",
    "SIP",
    "consolidated account statement",
    "statement",
    # Card value (#527): cashback, reward redemptions and fee reversals.
    "cashback",
    "reward",
    "annual fee",
    "membership",
    "renewal",
    "subscription",
)

# Gmail rejects very long queries; the composed query is ~1.2k characters.
MAX_QUERY_CHARS = 2000


def _term(value: str) -> str:
    return f'"{value}"' if " " in value else value


def sender_terms() -> list[str]:
    seen: set[str] = set()
    terms: list[str] = []
    for group in SENDER_ALLOWLIST.values():
        for sender in group:
            if sender not in seen:
                seen.add(sender)
                terms.append(_term(sender))
    return terms


def content_query() -> str:
    """The window-free finance predicate: allowlisted sender OR finance keyword."""
    senders = " OR ".join(sender_terms())
    keywords = " OR ".join(_term(keyword) for keyword in FINANCE_KEYWORDS)
    return f"(from:({senders}) OR ({keywords}))"


def after_clause(day: date) -> str:
    return f"after:{day.year:04d}/{day.month:02d}/{day.day:02d}"


def build_query(window_start: date) -> str:
    """``after:YYYY/MM/DD`` AND (sender allowlist OR finance keywords)."""
    query = f"{after_clause(window_start)} {content_query()}"
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("Gmail finance query exceeds its size bound")
    return query


def before_clause(day: date) -> str:
    return f"before:{day.year:04d}/{day.month:02d}/{day.day:02d}"


def build_extension_query(after: date, before: date) -> str:
    """The backward extension: ``[after, before)`` from bank / card senders only.

    No keywords and no merchant, wallet or investment senders: the older mail is
    read from ``banks_cards`` alone. Trust still comes from DKIM at processing.
    """
    senders = " OR ".join(_term(sender) for sender in SENDER_ALLOWLIST["banks_cards"])
    query = f"{after_clause(after)} {before_clause(before)} from:({senders})"
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("Gmail finance query exceeds its size bound")
    return query


def build_amazon_pay_query(window_start: date) -> str:
    """The one-time Amazon Pay re-read: its mail over the import window (#544).

    The incremental sync keeps only *new* mail, so Amazon Pay mail that arrived
    before ``amazonpay`` joined the sender search is read once through this query.
    """
    return f"{after_clause(window_start)} from:(amazonpay)"
