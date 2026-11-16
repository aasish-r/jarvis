"""The ledger's text normalisers: payee match keys, tags and places.

Pure functions, no DB. ``payee_match_key`` is the **one** normaliser for payee
rules: the REST rule surface, the email pipeline (T4) and "always for this
payee" (T7) all reduce a counterparty or merchant string through it, so two
spellings of one payee ("RAZ*Swiggy Bangalore", "swiggy@okhdfc") meet on one
key ("swiggy") and a rule written from either applies to both.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from app.domains.finance import places
from app.domains.finance.models import MAX_TAG_LENGTH, MAX_TAGS

# Payment-gateway prefixes that wrap the real merchant ("RAZ*Swiggy").
_GATEWAY_PREFIX = re.compile(
    r"^\s*(?:raz|razorpay|rzp|pyu|payu|ccav|ccavenue|cf|cashfree|bd|billdesk|paytm|"
    r"phonepe|gpay|jp|juspay|ipay|sq|rsp|am|ind)\s*\*\s*"
)
# UPI handles and e-mail-like suffixes ("@okhdfc", "@ybl").
_HANDLE = re.compile(r"@[a-z0-9.\-]*")
# A string that is only a VPA ("paytm.d92533186@pty"): its local part is the
# merchant's identity, digits and all.
_LONE_VPA = re.compile(r"^([a-z0-9][a-z0-9._\-]*)@[a-z][a-z0-9.\-]*$")
_LOCAL_SEPARATORS = re.compile(r"[._\-]+")
# Aggregator and channel words that name no merchant on their own ("Paytm",
# "PhonePe QR", "BharatPe merchant"); a key made only of these (or of single
# letters) identifies nobody.
_STUB_TOKENS = frozenset(
    {
        "paytm",
        "paytmqr",
        "qr",
        "bharatpe",
        "phonepe",
        "gpay",
        "googlepay",
        "google",
        "pay",
        "bhim",
        "mobikwik",
        "razorpay",
        "cashfree",
        "payu",
        "billdesk",
        "merchant",
    }
)
_MIN_KEY_LENGTH = 3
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
# Trailing legal-form suffixes (including the truncations alerts cut them to:
# "PRIV", "PRIVATE LIMIT", "PVT LT") and the country. Ordinary words such as
# "Company" are part of the name and stay.
_TRAILING_TOKENS = frozenset(
    {
        "pvt",
        "priv",
        "private",
        "ltd",
        "lt",
        "limit",
        "limite",
        "limited",
        "pte",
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

    Two shapes:

    - **A lone VPA** (``paytm.d92533186@pty``, ``VPA rajesh.k123@ybl``): the
      whole local part is the merchant's identity, **digits included**, so two
      QR merchants on one aggregator never share a rule. Its separators become
      spaces (``paytm d92533186``); a local part with no letters (a phone-number
      VPA) has no identity.
    - **A name** (anything else): lowercased; gateway prefixes (``RAZ*``,
      ``PYU*``, ``RSP*``), rail prefixes (``UPI/``), UPI handles, digit runs of
      three or more (ids, phone numbers, references), channel noise words, and
      trailing legal-form suffixes (also truncated: ``PRIV``, ``PVT LT``,
      ``PTE``), country and city are dropped; separators become single spaces.
      Only legal forms are stripped — "Agoda Company PTE LTD" is
      ``agoda company``.

    Either way, a result that is only noise — a bare phone number, a handle, a
    city, an aggregator stub ("Paytm", "PhonePe QR", "paytm d") or fewer than
    three characters — has no identity and returns ``None`` rather than a key
    that would make unrelated payments share a rule.
    """
    if not value:
        return None
    text = value.lower().strip()
    for _ in range(2):  # "UPI/RAZ*Swiggy" carries both wrappers.
        text = _RAIL_PREFIX.sub("", text)
        text = _GATEWAY_PREFIX.sub("", text)
    words = text.split()
    while words and words[0] in _NOISE_TOKENS:
        words = words[1:]
    if len(words) == 1 and (vpa := _LONE_VPA.match(words[0])):
        local = vpa.group(1)
        if not any(char.isalpha() for char in local):
            return None
        return _identifying(part for part in _LOCAL_SEPARATORS.split(local) if part)
    text = _HANDLE.sub(" ", text)
    text = _DIGIT_RUN.sub(" ", text)
    tokens = [token for token in _SEPARATORS.split(text) if token]
    tokens = [token for token in tokens if token not in _NOISE_TOKENS]
    return _identifying(_strip_trailing(tokens))


def _identifying(tokens: Iterable[str]) -> str | None:
    """The joined key, or ``None`` when it names no one (stubs, single letters)."""
    tokens = list(tokens)
    key = " ".join(tokens)
    if len(key) < _MIN_KEY_LENGTH:
        return None
    if all(token in _STUB_TOKENS or len(token) <= 1 for token in tokens):
        return None
    return key


def _tag_char(char: str) -> str:
    # Letters, digits and combining marks (Telugu/Hindi vowel signs) survive;
    # everything else is a word break.
    return char if unicodedata.category(char)[0] in "LNM" else "-"


def normalize_tag(value: str | None) -> str | None:
    """One tag in lower-kebab form (``"Vizag Trip"`` → ``"vizag-trip"``), ≤ 40 chars.

    Unicode-aware: "Café run" is ``café-run`` and a Telugu or Hindi tag keeps
    its script; only punctuation, symbols and spaces become dashes.
    """
    if not value:
        return None
    lowered = unicodedata.normalize("NFC", value).lower()
    tag = re.sub(r"-+", "-", "".join(_tag_char(char) for char in lowered)).strip("-")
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
    """A place as stored: the gazetteer city when the text names one (``Vizag`` ->
    ``Visakhapatnam``, a known toll plaza -> its nearest city), else whitespace
    collapsed and shouting/lowercase title-cased."""
    if not value:
        return None
    place = " ".join(value.split())
    if not place:
        return None
    known = places.canonical_city(place)
    if known is not None:
        return known
    if place.islower() or place.isupper():
        place = place.title()
    return place[:120]
