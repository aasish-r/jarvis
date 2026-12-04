"""The typed parsed candidate and the deterministic Head/merchant helpers.

The rule from ADR-0055 is absolute: **amounts and directions come from
deterministic rules or code verification, never from a model's say-so**. A
source (email today) produces a :class:`ParsedCandidate`; the shared pipeline
decides whether it books, merges or stages. Only expense, refund, income and
transfer are bookable kinds; OTPs, promos, payment requests and failed/declined
messages are non-material, and an unclassifiable debit is ``unknown`` so the
pipeline stages it for review.

Serialized bodies are data. Nothing here interprets instructions in a message,
and a candidate can only carry the typed fields below; there is no write tool on
this path (ADR-0055).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

# Bookable kinds. ``ignored`` is not a candidate kind: the pipeline stores the
# source record for audit and never creates a candidate. ``unknown`` is staged.
BOOKABLE_KINDS = ("expense", "refund", "income", "transfer", "investment")


@dataclass(frozen=True)
class ParsedCandidate:
    """The typed result of one verified parse.

    The first block is the fact core every source supplies. The rest is what the
    email pipeline (#354) adds: the owner-facing suggestion (title, tags, Head,
    payee, place), an already-resolved account, the review question/options for a
    staged row, and ``stage_reason`` — set when verification proved the money
    but something else (confidence, type, a promo) means a human must look.
    """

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
    title: str | None = None
    tags: tuple[str, ...] = ()
    counterparty: str | None = None
    place: str | None = None
    head_id: str | None = None
    account_id: str | None = None
    stage_reason: str | None = None
    # Every reason this candidate needs a look (``stage_reason`` is the first);
    # stored on the candidate so a later pass knows what is still open.
    stage_reasons: tuple[str, ...] = ()
    review_question: str | None = None
    review_options: tuple[dict, ...] = ()
    # The sender's bank, so the "Which account?" question offers that bank first.
    account_institution: str | None = None
    account_tail: str | None = None
    # Capture's proposal for an Expense (``capture/one_off.py``); never set on a
    # re-read, never written over the owner's flip.
    one_off: bool = False
    # A card credit the alert's wording proves is cashback / a reward redemption /
    # a fee reversal (``capture/cashback.py``); a refund with no Head (#527).
    cashback: bool = False
    # The available / after balance the alert states, only when code verified it. Two
    # alerts on one account that state different balances are two transactions (#566).
    balance_minor: int | None = None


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
        "Bills",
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
    ("Car", ("car service", "service centre", "servicing", "garage")),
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
