"""FASTag tolls: the tag is the account, the plaza is the place (#354).

A FASTag toll alert ("Toll transaction of Rs 45.00 at DukkavanipalemTollPlaza for
TG08BG5569") names no bank account: the money leaves the tag's wallet, and the tag
is identified by the vehicle it is stuck on. :func:`read` (pure, over the text the
model saw) finds that identity and the toll's facts by code, never from the model:

- **Toll wording** (``toll plaza`` / ``TollPlaza`` / ``toll transaction`` / ``plaza`` /
  ``parking``) **and** an Indian registration number (``TG08BG5569``: a state code,
  1–2 digits, up to 3 letters, 4 digits; spaces or hyphens allowed) or a numbered tag
  id. Without both it is not a toll.
- **Identity**: the vehicle number (``last4`` = its last four digits) on a ``wallet``
  account named "<Issuer> FASTag".
- **Plaza**: the name after "at" (preferring one with toll/plaza wording), else the
  model's merchant when the text states it. :func:`pretty_plaza` turns
  ``DukkavanipalemTollPlaza`` into ``Dukkavanipalem toll plaza``.
- **Dedupe key**: a return trip pays the same plaza the same amount the same day, so
  amount + day never says "duplicate" for a toll. The key is the toll's own
  transaction reference (≥ 8 digits), else the vehicle + date + time of day the alert
  states; :data:`KEY_PREFIX` marks it so the matcher compares tolls by key only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

KEY_PREFIX = "toll:"
TOLL_TAGS = ("car", "toll")
TOLL_HEAD = "Travel"

# Indian state / UT registration codes (old and new).
_STATES = (
    "AN|AP|AR|AS|BR|CG|CH|DD|DL|DN|GA|GJ|HP|HR|JH|JK|KA|KL|LA|LD|MH|ML|MN|MP|MZ|NL|OD|OR|PB"
    "|PY|RJ|SK|TG|TN|TR|TS|UK|UA|UP|WB"
)
_VEHICLE_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?P<state>{_STATES})[\s\-]?(?P<district>\d{{1,2}})[\s\-]?"
    r"(?P<series>[A-Z]{0,3})[\s\-]?(?P<number>\d{4})(?![A-Za-z0-9])"
)
_TAG_ID_RE = re.compile(
    r"\b(?:fastag|tag)\s*(?:id|no\.?|number)\s*[:#\-]?\s*(?P<tag>[0-9A-Z]{8,24})\b", re.IGNORECASE
)
_TOLL_RE = re.compile(
    r"toll\s*plaza|toll\s*(?:txn|transaction|charge|fee|payment)|\bplaza\b|\bparking\b",
    re.IGNORECASE,
)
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
    last4: str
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
            who = self.vehicle or self.last4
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


def _vehicle(body: str) -> str | None:
    found = {
        "".join(match.group("state", "district", "series", "number"))
        for match in _VEHICLE_RE.finditer(body)
    }
    return found.pop() if len(found) == 1 else None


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


def read(body: str, *, model_names: list[str | None] | None = None) -> Toll | None:
    """The toll a FASTag alert describes, or ``None`` when it is not one."""
    if not body or not _TOLL_RE.search(body):
        return None
    vehicle = _vehicle(body)
    last4 = vehicle[-4:] if vehicle else _tag_digits(body)
    if not last4:
        return None
    time_match = _TIME_RE.search(body)
    return Toll(
        vehicle=vehicle,
        last4=last4,
        plaza=_plaza(body, model_names or []),
        reference=_reference(body),
        time_of_day=time_match.group(0) if time_match else None,
    )


def is_toll_key(reference: str | None) -> bool:
    return bool(reference) and reference.startswith(KEY_PREFIX)
