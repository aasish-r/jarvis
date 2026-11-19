"""FASTag tolls: the tag is the account, the plaza is the place (#354).

A FASTag toll alert ("Toll transaction of Rs 45.00 at DukkavanipalemTollPlaza for
TG08BG5569") names no bank account: the money leaves the tag's wallet, and the tag
is identified by the vehicle it is stuck on. :func:`read` (pure, over the text the
model saw) finds that identity and the toll's facts by code, never from the model:

- **Toll wording by the amount** (``toll plaza`` / ``TollPlaza`` / ``toll transaction``
  within reach of the amount; a bare ``plaza`` / ``parking`` only in FASTag mail; never
  ``toll plazas`` marketing) **and** an Indian registration number (``TG08BG5569``: a
  state code, 1–2 digits, a 1–3 letter series, 4 digits; spaces or hyphens allowed —
  no series only right after a vehicle cue, so a PIN code "MH 400013" is not a car) or
  a numbered tag id. A recharge / top-up / load / credit / reversal / refund is never a
  toll. Without all of it, it is not a toll.
- **Identity**: the vehicle number (``last4`` = its last four digits) on a ``wallet``
  account named "<Issuer> FASTag <vehicle>".
- **Plaza**: the name after "at" (preferring one with toll/plaza wording), else the
  model's merchant when the text states it. :func:`pretty_plaza` turns
  ``DukkavanipalemTollPlaza`` into ``Dukkavanipalem toll plaza``.
- **Dedupe key**: a return trip pays the same plaza the same amount the same day, so
  amount + day never says "duplicate" for a toll. The key is the toll's own
  transaction reference (≥ 8 digits), else the vehicle + date + the time of day of the
  toll's own sentence (or the model's time when the body states it); :data:`KEY_PREFIX`
  marks it so the matcher compares tolls by key only. A toll with no key
  (:data:`KEYLESS_PREFIX`) is only ever a *possible* repeat of the same tag, plaza,
  amount and day — asked, never merged.
- **Recharges** are money moved into the tag, never a toll: :func:`read_recharge`
  reads the issuer's "your tag was recharged" alert as a credit on the tag's wallet,
  and :mod:`~app.domains.finance.capture.own_money` makes the paying debit a transfer
  into the tag (:func:`says_recharge`) and pairs the two.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from app.domains.finance.capture.amounts import money_figures

KEY_PREFIX = "toll:"
TOLL_TAGS = ("car", "toll")
TOLL_HEAD = "Travel"

# Indian state / UT registration codes (old and new).
_STATES = (
    "AN|AP|AR|AS|BR|CG|CH|DD|DL|DN|GA|GJ|HP|HR|JH|JK|KA|KL|LA|LD|MH|ML|MN|MP|MZ|NL|OD|OR|PB"
    "|PY|RJ|SK|TG|TN|TR|TS|UK|UA|UP|WB"
)


def _plate(series: str) -> str:
    return (
        rf"(?P<state>{_STATES})[\s\-]?(?P<district>\d{{1,2}})[\s\-]?"
        rf"(?P<series>[A-Z]{{{series}}})[\s\-]?(?P<number>\d{{4}})(?![A-Za-z0-9])"
    )


# A registration number has a 1-3 letter series ("TG08BG5569"); without one
# ("MH 400013" is a PIN code) it counts only right after a vehicle cue.
_VEHICLE_RE = re.compile(r"(?<![A-Za-z0-9])" + _plate("1,3"))
_CUED_VEHICLE_RE = re.compile(
    r"(?i:\b(?:for|vehicle|veh|reg(?:istration)?)(?:\s+(?:no\.?|number|vehicle))?)\s*[:.#]?\s*"
    + _plate("0,3")
)
_TAG_ID_RE = re.compile(
    r"\b(?:fastag|tag)\s*(?:id|no\.?|number)\s*[:#\-]?\s*(?P<tag>[0-9A-Z]{8,24})\b", re.IGNORECASE
)
# Toll wording: a toll plaza (never "toll plazas", which is marketing), a toll
# transaction / charge. A bare plaza or parking counts only in FASTag mail.
_TOLL_RE = re.compile(
    r"toll\s*plaza\b|tollplaza\b|\btoll\s*(?:txn|transaction|charge|fee|deduction)\b",
    re.IGNORECASE,
)
_WEAK_TOLL_RE = re.compile(r"\bplaza\b|\bparking\b", re.IGNORECASE)
_FASTAG_RE = re.compile(r"\bfastag\b|\bfas\s?tag\b", re.IGNORECASE)
# Money into the tag (a recharge / top-up) or back from a toll is never a toll.
_NOT_TOLL_RE = re.compile(
    r"recharg|top[\s\-]?up|\bload(?:ed)?\b|\bcredited\b|revers|refund", re.IGNORECASE
)
# The toll wording must sit by the amount, in the alert's own sentence.
_NEAR_AMOUNT = 120
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])|\n+")
_PLAZA_WORD_RE = re.compile(r"toll|plaza|parking", re.IGNORECASE)
_AT_RE = re.compile(
    r"\bat\s+(?P<name>[A-Za-z][A-Za-z0-9&'.\- ]{1,80}?)"
    r"(?=\s+(?:for|on|via|with|dated|from|vehicle|by)\b|\s*[,;(]|\.\s|\.$|\s*\n|\s*$)",
    re.IGNORECASE,
)
_REF_RE = re.compile(
    r"\b(?:transaction|txn|trans|toll\s+txn)\.?\s*(?:id|ref(?:erence)?|no\.?|number|#)"
    r"\s*[:#\-]?\s*(?P<ref>[A-Za-z0-9]{8,32})\b",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)")
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")
_TOLL_PLAZA_RE = re.compile(r"\btoll\s*plaza\b", re.IGNORECASE)


@dataclass(frozen=True)
class Toll:
    """What code read from one FASTag toll alert."""

    vehicle: str | None  # "TG08BG5569"
    last4: str | None  # None: a tag the alert names only by its issuer ("ICICI FASTag")
    plaza: str | None  # as written ("DukkavanipalemTollPlaza")
    reference: str | None  # the toll's own transaction id (>= 8 digits)
    time_of_day: str | None  # "14:23" or "14:23:11"

    @property
    def pretty_plaza(self) -> str | None:
        return pretty_plaza(self.plaza)

    @property
    def title(self) -> str:
        pretty = self.pretty_plaza
        return f"Toll at {pretty}" if pretty else "Toll"

    def key(self, occurred_on: date | None) -> str | None:
        """The dedupe key: the toll's reference, else vehicle + date + time stated."""
        if self.reference:
            return f"{KEY_PREFIX}{self.reference}"
        if self.time_of_day and occurred_on is not None:
            who = self.vehicle or self.last4 or "tag"
            return f"{KEY_PREFIX}{who}:{occurred_on.isoformat()}T{self.time_of_day}"
        return None


def wallet_name(institution: str | None) -> str:
    """ "ICICI Bank" -> "ICICI FASTag" (the account name and its question)."""
    short = re.sub(r"\s+bank$", "", (institution or "").strip(), flags=re.IGNORECASE).strip()
    return f"{short} FASTag" if short else "FASTag"


def pretty_plaza(plaza: str | None) -> str | None:
    """``DukkavanipalemTollPlaza`` -> ``Dukkavanipalem toll plaza``.

    CamelCase is split, shouting is title-cased word by word, and the plaza words
    read in lower case; a bare name gains " toll plaza".
    """
    if not plaza or not plaza.strip():
        return None
    text = _CAMEL_RE.sub(" ", " ".join(plaza.split()))
    words = [
        word.capitalize() if word.isupper() and len(word) > 2 else word for word in text.split()
    ]
    text = " ".join(words)
    text = _TOLL_PLAZA_RE.sub("toll plaza", text)
    text = re.sub(r"\b(Toll|Plaza|Parking)\b", lambda m: m.group(1).lower(), text)
    if not _PLAZA_WORD_RE.search(text):
        text = f"{text} toll plaza"
    return text[:120]


# A sentence that only tells the holder how to act ("If you wish to recharge your
# FASTag, click here", "To recharge your FASTag using UPI ...") says nothing about
# this transaction, so its recharge wording never rules a toll out.
_ADVICE_RE = re.compile(
    r"click\s+here|\bif\s+you\s+wish\b|^\s*(?:to|please)\s+(?:recharge|top[\s\-]?up|load)\b",
    re.IGNORECASE,
)


def _says_not_toll(body: str) -> bool:
    """Recharge / credit / reversal / refund wording outside the holder's advice."""
    return any(
        _NOT_TOLL_RE.search(sentence) and not _ADVICE_RE.search(sentence)
        for sentence in _SENTENCE_RE.split(body)
    )


def _vehicle(body: str) -> str | None:
    found = {
        "".join(match.group("state", "district", "series", "number")).upper()
        for pattern in (_VEHICLE_RE, _CUED_VEHICLE_RE)
        for match in pattern.finditer(body)
    }
    return found.pop() if len(found) == 1 else None


def _toll_spans(body: str) -> list[tuple[int, int]]:
    spans = [(m.start(), m.end()) for m in _TOLL_RE.finditer(body)]
    if _FASTAG_RE.search(body):
        spans += [(m.start(), m.end()) for m in _WEAK_TOLL_RE.finditer(body)]
    return spans


def _near_amount(body: str, spans: list[tuple[int, int]], amount_minor: int | None) -> bool:
    figures = [
        figure
        for figure in money_figures(body)
        if not figure.foreign and (amount_minor is None or figure.value == amount_minor)
    ]
    return any(
        abs(figure.start - start) <= _NEAR_AMOUNT or abs(end - figure.end) <= _NEAR_AMOUNT
        for figure in figures
        for start, end in spans
    )


def _time_of_day(body: str, spans: list[tuple[int, int]], stated: str | None) -> str | None:
    """The toll's time: the one the model read when the body states it, else a time
    in the toll's own sentence (never a footer's "Call us 09:00 to 18:00")."""
    stated_match = _TIME_RE.search(stated or "")
    if stated_match and stated_match.group(0) in body:
        return stated_match.group(0)
    start = 0
    for sentence in _SENTENCE_RE.split(body):
        begin = body.find(sentence, start)
        end = begin + len(sentence)
        start = end
        if any(begin <= span_start < end for span_start, _ in spans):
            match = _TIME_RE.search(sentence)
            if match:
                return match.group(0)
    return None


def vehicles_in(text: str) -> set[str]:
    """Every registration number (with a series) a text names, run together."""
    return {
        "".join(match.group("state", "district", "series", "number"))
        for match in _VEHICLE_RE.finditer(text)
    }


def _tag_digits(body: str) -> str | None:
    match = _TAG_ID_RE.search(body)
    if match is None:
        return None
    tag = match.group("tag")
    return tag[-4:] if tag[-4:].isdigit() else None


def _plaza(body: str, model_names: list[str | None]) -> str | None:
    names = [match.group("name").strip(" .-") for match in _AT_RE.finditer(body)]
    for name in names:
        if _PLAZA_WORD_RE.search(name):
            return name
    lowered = body.lower()
    for name in model_names:
        name = (name or "").strip()
        if len(name) >= 3 and name.lower() in lowered and not _VEHICLE_RE.search(name):
            return name
    return names[0] if names else None


def _reference(body: str) -> str | None:
    for match in _REF_RE.finditer(body):
        ref = match.group("ref")
        if sum(char.isdigit() for char in ref) >= 8:
            return ref
    return None


def read(
    body: str,
    *,
    amount_minor: int | None = None,
    stated_time: str | None = None,
    model_names: list[str | None] | None = None,
) -> Toll | None:
    """The toll a FASTag alert describes, or ``None`` when it is not one."""
    if not body or _says_not_toll(body):
        return None
    spans = _toll_spans(body)
    if not spans or not _near_amount(body, spans, amount_minor):
        return None
    vehicle = _vehicle(body)
    last4 = vehicle[-4:] if vehicle else _tag_digits(body)
    if not last4:
        return None
    return Toll(
        vehicle=vehicle,
        last4=last4,
        plaza=_plaza(body, model_names or []),
        reference=_reference(body),
        time_of_day=_time_of_day(body, spans, stated_time),
    )


def read_cued(
    body: str,
    *,
    subject: str | None,
    merchant: str | None,
    stated_time: str | None = None,
    model_names: list[str | None] | None = None,
) -> Toll | None:
    """A toll the issuer's own FASTag alert describes without a vehicle in reach.

    Some issuers' alerts (ICICI's "FASTag transaction alert") name no vehicle, or
    put the plaza in a table far from the amount, so :func:`read` misses them. The
    caller has already proven the sender (a DKIM-signed bank), the amount and a
    debit the model read as spending; here the **subject** must say FASTag and the
    model's merchant must be a toll plaza the body itself names (its name, or toll
    wording). Recharge / top-up / load / credit / reversal / refund wording still
    rules it out. The wallet is then the issuer's tag unless a vehicle is read.
    """
    if not body or not _FASTAG_RE.search(subject or "") or _says_not_toll(body):
        return None
    merchant = (merchant or "").strip()
    if not (_TOLL_RE.search(merchant) or _TOLL_PLAZA_RE.search(_CAMEL_RE.sub(" ", merchant))):
        return None
    core = _PLAZA_WORD_RE.sub(" ", _CAMEL_RE.sub(" ", merchant))
    core = " ".join(core.split())
    named = len(core) >= 3 and re.search(
        r"\s*".join(re.escape(word) for word in core.split()), body, re.IGNORECASE
    )
    spans = _toll_spans(body)
    if not (named or spans):
        return None
    vehicle = _vehicle(body)
    return Toll(
        vehicle=vehicle,
        last4=vehicle[-4:] if vehicle else _tag_digits(body),
        plaza=_plaza(body, [merchant, *(model_names or [])]) if spans else merchant,
        reference=_reference(body),
        time_of_day=_time_of_day(body, spans, stated_time),
    )


# --- Recharges: money moved into the tag ---------------------------------------

# Money put into a tag or wallet: a recharge, a top-up, a load, "add money".
LOAD_RE = re.compile(r"recharg|top[\s\-]?up|\bload(?:ed|ing)?\b|\badd(?:ed)?\s+money\b", re.I)
# A recharge that did not happen, or money coming back, is never a load.
_NOT_LOAD_RE = re.compile(r"revers|refund|\bfail|unsuccessful|declined", re.IGNORECASE)


def says_fastag(text: str | None) -> bool:
    return bool(_FASTAG_RE.search(text or ""))


def says_load(text: str | None) -> bool:
    """Load wording, with no failure or money coming back."""
    text = text or ""
    return bool(LOAD_RE.search(text)) and not _NOT_LOAD_RE.search(text)


def says_recharge(text: str | None) -> bool:
    """FASTag wording and load wording (:func:`says_load`)."""
    return says_fastag(text) and says_load(text)


@dataclass(frozen=True)
class Recharge:
    """The tag a FASTag issuer's "your tag was recharged" alert names."""

    vehicle: str | None
    last4: str | None  # None: the issuer's tag, named by no vehicle or tag id


def read_recharge(body: str, *, subject: str | None) -> Recharge | None:
    """The tag an issuer's recharge alert credits ("Your ICICI Bank FASTag
    TG08BG5569 has been recharged with Rs.500.00"), or ``None``.

    The caller has proven a bank sender, no bank account digits and no debit
    wording: this is the money arriving in the tag, the other side of the bank or
    card debit that paid for it (:mod:`own_money` pairs the two).
    """
    said = "\n".join(s for s in _SENTENCE_RE.split(body or "") if not _ADVICE_RE.search(s))
    if not body or not says_recharge(f"{subject or ''}\n{said}"):
        return None
    vehicle = _vehicle(body)
    return Recharge(vehicle=vehicle, last4=vehicle[-4:] if vehicle else _tag_digits(body))


# A toll with no key of its own: matched only as a possible repeat (same tag,
# plaza, amount and day), never merged.
KEYLESS_PREFIX = f"{KEY_PREFIX}rec:"


def is_toll_key(reference: str | None) -> bool:
    return bool(reference) and reference.startswith(KEY_PREFIX)


def is_keyless(reference: str | None) -> bool:
    return bool(reference) and reference.startswith(KEYLESS_PREFIX)
