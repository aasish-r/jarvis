"""The ledger's text normalisers: payee match keys, tags and places.

Pure functions, no DB. ``payee_match_key`` is the **one** normaliser for payee
rules: the REST rule surface, the email pipeline (T4) and "always for this
payee" (T7) all reduce a counterparty or merchant string through it, so two
spellings of one payee ("RAZ*Swiggy Bangalore", "swiggy@okhdfc") meet on one
key ("swiggy") and a rule written from either applies to both.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.domains.finance.models import MAX_TAG_LENGTH, MAX_TAGS

# Payment-gateway prefixes that wrap the real merchant ("RAZ*Swiggy").
_GATEWAY_PREFIX = re.compile(
    r"^\s*(?:raz|razorpay|rzp|pyu|payu|ccav|ccavenue|cf|cashfree|bd|billdesk|paytm|"
    r"phonepe|gpay|jp|juspay|ipay|sq)\s*\*\s*"
)
# UPI handles and e-mail-like suffixes ("@okhdfc", "@ybl").
_HANDLE = re.compile(r"@[a-z0-9.\-]*")
# Rail/channel prefixes glued to the payee ("UPI/", "UPI-").
_RAIL_PREFIX = re.compile(r"^\s*(?:upi|imps|neft|rtgs|pos|ecom|vpa)\s*[/\-:]\s*")
# Ids, phone numbers and reference digits: any run of three or more digits.
_DIGIT_RUN = re.compile(r"\d{3,}")
_SEPARATORS = re.compile(r"[^a-z0-9]+")

# Whole tokens that are channel/reference noise wherever they appear.
_NOISE_TOKENS = frozenset(
    {
        "upi",
        "vpa",
        "imps",
        "neft",
        "rtgs",
        "pos",
        "ecom",
        "ref",
        "refno",
        "txn",
        "txnid",
        "utr",
        "nach",
        "ach",
    }
)
# Trailing corporate suffixes and the country.
_TRAILING_TOKENS = frozenset(
    {
        "pvt",
        "private",
        "ltd",
        "limited",
        "llp",
        "inc",
        "corp",
        "co",
        "in",
        "ind",
        "india",
    }
)
# Trailing city names (single and multi-word), stripped from the end only so a
# payee called "Hyderabad Biryani House" keeps its name.
_TRAILING_PLACES = tuple(
    sorted(
        (
            ("new", "delhi"),
            ("navi", "mumbai"),
            ("delhi",),
            ("mumbai",),
            ("bombay",),
            ("bangalore",),
            ("bengaluru",),
            ("hyderabad",),
            ("secunderabad",),
            ("chennai",),
            ("madras",),
            ("kolkata",),
            ("calcutta",),
            ("pune",),
            ("ahmedabad",),
            ("gurgaon",),
            ("gurugram",),
            ("noida",),
            ("jaipur",),
            ("kochi",),
            ("cochin",),
            ("visakhapatnam",),
            ("vizag",),
            ("vijayawada",),
            ("guntur",),
            ("warangal",),
            ("tirupati",),
            ("mysore",),
            ("mysuru",),
            ("coimbatore",),
            ("lucknow",),
            ("chandigarh",),
            ("indore",),
            ("bhopal",),
            ("nagpur",),
            ("surat",),
            ("goa",),
            ("thane",),
        ),
        key=len,
        reverse=True,
    )
)


def _strip_trailing(tokens: list[str]) -> list[str]:
    changed = True
    while tokens and changed:
        changed = False
        if tokens[-1] in _TRAILING_TOKENS:
            tokens = tokens[:-1]
            changed = True
            continue
        for place in _TRAILING_PLACES:
            if len(tokens) >= len(place) and tuple(tokens[-len(place) :]) == place:
                tokens = tokens[: -len(place)]
                changed = True
                break
    return tokens


def payee_match_key(value: str | None) -> str | None:
    """The normalised key a payee rule matches on, or ``None`` when nothing is left.

    Lowercases; drops gateway prefixes (``RAZ*``, ``PYU*``), rail prefixes
    (``UPI/``), UPI handles (``@okhdfc``), digit runs of three or more (ids,
    phone numbers, references), channel noise words, and trailing corporate
    suffixes, country and city. Separators (``_ . * / , -``) become single
    spaces. A string that is only noise — a bare phone number, a handle, a
    city — has no identity and returns ``None`` rather than a key that would
    make unrelated payments share a rule.
    """
    if not value:
        return None
    text = value.lower()
    text = _HANDLE.sub(" ", text)
    for _ in range(2):  # "UPI/RAZ*Swiggy" carries both wrappers.
        text = _RAIL_PREFIX.sub("", text)
        text = _GATEWAY_PREFIX.sub("", text)
    text = _DIGIT_RUN.sub(" ", text)
    tokens = [token for token in _SEPARATORS.split(text) if token]
    tokens = [token for token in tokens if token not in _NOISE_TOKENS]
    tokens = _strip_trailing(tokens)
    key = " ".join(tokens)
    return key or None


def normalize_tag(value: str | None) -> str | None:
    """One tag in lower-kebab form (``"Vizag Trip"`` → ``"vizag-trip"``), ≤ 40 chars."""
    if not value:
        return None
    tag = _SEPARATORS.sub("-", value.lower()).strip("-")
    tag = tag[:MAX_TAG_LENGTH].rstrip("-")
    return tag or None


def normalize_tags(values: Iterable[str | None] | None) -> list[str]:
    """Tags as stored: lower-kebab, de-duplicated in order, at most eight.

    Normalisation never raises: a ninth tag or an over-long one is trimmed, the
    same way for the owner, the Assistant and automated capture.
    """
    tags: list[str] = []
    for value in values or ():
        tag = normalize_tag(value)
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) == MAX_TAGS:
            break
    return tags


def normalize_place(value: str | None) -> str | None:
    """A place as shown: whitespace collapsed, shouting/lowercase title-cased."""
    if not value:
        return None
    place = " ".join(value.split())
    if not place:
        return None
    if place.islower() or place.isupper():
        place = place.title()
    return place[:120]
