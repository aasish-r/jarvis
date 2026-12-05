"""FASTag tolls: the model reads, code verifies (#354, #565).

A FASTag issuer's toll alert ("ICICI Bank FASTag transaction alert", "Toll transaction
of Rs 45.00 at DukkavanipalemTollPlaza for TG08BG5569") names no bank account: the money
leaves the tag's wallet, and the tag is identified by the vehicle it is stuck on. The
extraction model says whether the mail is a toll or a recharge (``fastag``) and which
vehicle it names; :mod:`~app.domains.finance.capture.verify` checks the sender and the
amount, and this module's pure functions check the rest against the text the model saw:

- **Vehicle** (:func:`verified_vehicle`): a valid Indian registration number
  (``TG08BG5569``: a state code, 1-2 digits, a 1-3 letter series, 4 digits; spaces or
  hyphens allowed) that the body writes somewhere other than inside a UPI handle
  (``netc.MH01ES1234@icici`` is an example, not the owner's car). It names a ``wallet``
  account "<Issuer> FASTag <vehicle>" (``last4`` = its last four digits); with none, the
  issuer's own tag.
- **Plaza** (:func:`plaza_in`): the model's merchant / place / counterparty, only when the
  body itself names it. :func:`pretty_plaza` turns ``DukkavanipalemTollPlaza`` into
  ``Dukkavanipalem toll plaza``.
- **Time** (:func:`time_in`): the time the model read, only when the body states it.
- **Dedupe key**: a return trip pays the same plaza the same amount the same day, so
  amount + day never says "duplicate" for a toll. The key is the toll's own verified
  transaction reference, else the vehicle + date + time of day; :data:`KEY_PREFIX` marks it
  so the matcher compares tolls by key only. A toll with no key (:data:`KEYLESS_PREFIX`)
  is only ever a *possible* repeat of the same tag, plaza, amount and day: asked, never merged.
- **Recharges** are money moved into the tag, never a toll: the issuer's "your tag was
  recharged" alert is a credit on the tag's wallet, and
  :mod:`~app.domains.finance.capture.own_money` makes the paying debit a transfer into the
  tag (:func:`says_recharge`) and pairs the two.

No wording rule decides whether a mail is a toll: two ICICI footer changes broke those.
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

# A registration number has a 1-3 letter series ("TG08BG5569"); without one
# ("MH 400013" is a PIN code) it is not a plate.
_VEHICLE_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?P<state>{_STATES})[\s\-]?(?P<district>\d{{1,2}})[\s\-]?"
    r"(?P<series>[A-Z]{1,3})[\s\-]?(?P<number>\d{4})(?![A-Za-z0-9])"
)
_FASTAG_RE = re.compile(r"\bfastag\b|\bfas\s?tag\b", re.IGNORECASE)
_PLAZA_WORD_RE = re.compile(r"toll|plaza|parking", re.IGNORECASE)
_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)")
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")
_TOLL_PLAZA_RE = re.compile(r"\btoll\s*plaza\b", re.IGNORECASE)


@dataclass(frozen=True)
class Toll:
    """What code verified from one FASTag toll alert and the model's reading of it."""

    vehicle: str | None  # "TG08BG5569"
    last4: str | None  # None: a tag the alert names only by its issuer ("ICICI FASTag")
    plaza: str | None  # as the model wrote it, when the body names it
    reference: str | None  # the toll's own transaction id, verified in the body
    time_of_day: str | None  # "14:23" or "14:23:11", stated in the body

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


def vehicles_in(text: str) -> set[str]:
    """Every registration number (with a series) a text names, run together."""
    return {
        "".join(match.group("state", "district", "series", "number"))
        for match in _VEHICLE_RE.finditer(text)
    }


def verified_vehicle(model_vehicle: str | None, body: str) -> str | None:
    """The model's vehicle, only when it is a plate the body writes outside a UPI handle.

    ``"tg 08 bg-5569"`` -> ``"TG08BG5569"``. A plate that appears only as an example in
    the UPI hint (``netc.MH01ES1234@icici``), or not at all, is not the owner's vehicle.
    """
    wanted = re.sub(r"[\s\-]", "", (model_vehicle or "").upper())
    match = _VEHICLE_RE.fullmatch(wanted) if wanted else None
    if match is None:
        return None
    upper = body.upper()
    for found in _VEHICLE_RE.finditer(upper):
        plate = "".join(found.group("state", "district", "series", "number"))
        if plate == wanted and not upper[found.end() :].startswith("@"):
            return wanted
    return None


def plaza_in(body: str, names: list[str | None]) -> str | None:
    """The first of the model's names (merchant, place, counterparty) the body names too.

    Compared by its own words: CamelCase split, toll / plaza words dropped, the rest
    matched whitespace-tolerantly. Returned as the model wrote it.
    """
    for name in names:
        name = (name or "").strip()
        core = " ".join(_PLAZA_WORD_RE.sub(" ", _CAMEL_RE.sub(" ", name)).split())
        if len(core) >= 3 and re.search(
            r"\s*".join(re.escape(word) for word in core.split()), body, re.IGNORECASE
        ):
            return name
    return None


def time_in(body: str, stated: str | None) -> str | None:
    """The time of day the model read, only when that exact time is written in the body.

    Returned on the 24-hour clock: "05:05:00 p.m" in the body gives "17:05:00", so the
    same clock time in the morning and in the evening never share a key.
    """
    match = _TIME_RE.search(stated or "")
    if not match or match.group(0) not in body:
        return None
    hour, minute, second = match.group(1), match.group(2), match.group(3)
    meridiem = re.search(rf"{re.escape(match.group(0))}\s*([ap])\.?\s?m\b", body, re.IGNORECASE)
    if meridiem and int(hour) <= 12:
        pm = meridiem.group(1).lower() == "p"
        hour = f"{int(hour) % 12 + (12 if pm else 0):02d}"
    return ":".join(part for part in (hour, minute, second) if part is not None)


# A sentence that tells the holder what to do ("To recharge your FASTag, click here",
# "By clicking on the raise dispute/recharge links ..."): not the alert's own news.
_ADVICE_RE = re.compile(
    r"\bclick|\bto\s+(?:re)?charge\b|\bto\s+top[\s\-]?up\b|\bfor example\b"
    r"|\bthrough upi\b|\bdispute\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def news_sentences(text: str | None) -> list[str]:
    """The sentences of a text that are not advice to the holder."""
    return [
        sentence
        for sentence in _SENTENCE_SPLIT_RE.split(text or "")
        if sentence.strip() and not _ADVICE_RE.search(sentence)
    ]


def says_news_load(text: str | None) -> bool:
    """Load wording in a sentence that is not advice (:func:`says_load`)."""
    return any(says_load(sentence) for sentence in news_sentences(text))


def pays_for_load(amount: str | None, body: str, payees: list[str | None]) -> bool:
    """A payment *for* a recharge: its payee, or the sentence stating the amount, says load.

    The tag's own toll alert never does; a bank debit "towards FASTAG RECHARGE PAYTM" does.
    """
    if any(says_load(payee) for payee in payees):
        return True
    digits = _amount_digits(amount)
    return bool(digits) and any(
        digits in _amount_digits(sentence) and says_load(sentence)
        for sentence in news_sentences(body)
    )


def _amount_digits(text: str | None) -> str:
    """Digits only, so grouping commas and spaces inside a number never matter."""
    text = re.sub(r"\.00(?!\d)", "", text or "")
    return "".join(ch for ch in text if ch.isdigit())


# --- Wording other modules read: money put into a tag ---------------------------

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


# A toll with no key of its own: matched only as a possible repeat (same tag,
# plaza, amount and day), never merged.
KEYLESS_PREFIX = f"{KEY_PREFIX}rec:"


def is_toll_key(reference: str | None) -> bool:
    return bool(reference) and reference.startswith(KEY_PREFIX)


def is_keyless(reference: str | None) -> bool:
    return bool(reference) and reference.startswith(KEYLESS_PREFIX)
