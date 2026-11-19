"""Statement password patterns, derived in memory from the Statement identity (#528).

Card issuers lock a statement PDF with a password built from details the owner
already knows: the first letters of the name plus the day and month of birth, the
card's last four digits, the PAN. Each issuer has a small table of those known
patterns here, one **id** per pattern. Capture tries the derived candidates
against a PDF in memory; only the id of the one that opened it is ever stored
(per card account), never the derived password and never an identity field.

Pure: no I/O, no logging. The identity never leaves this module's callers except
as candidate passwords handed straight to ``cas_pdf.open_statement``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
LAST4_RE = re.compile(r"^[0-9]{4}$")


@dataclass(frozen=True)
class Identity:
    """What the owner entered. ``repr`` hides everything: it can never reach a log."""

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    pan: str | None = None
    card_last4s: tuple[str, ...] = field(default_factory=tuple)

    def __repr__(self) -> str:  # pragma: no cover - the point is that nothing shows
        return "Identity(<hidden>)"

    __str__ = __repr__


def _letters(value: str | None) -> str:
    return re.sub(r"[^A-Za-z]", "", value or "")


def _name4(identity: Identity) -> str | None:
    """The first four letters of the name: the first name, topped up by the last."""
    letters = _letters(identity.first_name)
    if len(letters) < 4:
        letters += _letters(identity.last_name)
    return letters[:4] if len(letters) >= 4 else None


def _ddmm(identity: Identity) -> str | None:
    dob = identity.date_of_birth
    return f"{dob.day:02d}{dob.month:02d}" if dob else None


def _ddmmyyyy(identity: Identity) -> str | None:
    dob = identity.date_of_birth
    return f"{dob.day:02d}{dob.month:02d}{dob.year:04d}" if dob else None


def _name_ddmm(case: Callable[[str], str]) -> Callable[[Identity, str | None], str | None]:
    def build(identity: Identity, _last4: str | None) -> str | None:
        name, ddmm = _name4(identity), _ddmm(identity)
        return case(name) + ddmm if name and ddmm else None

    return build


def _name_card4(case: Callable[[str], str]) -> Callable[[Identity, str | None], str | None]:
    def build(identity: Identity, last4: str | None) -> str | None:
        name = _name4(identity)
        return case(name) + last4 if name and last4 else None

    return build


def _card4_ddmm(identity: Identity, last4: str | None) -> str | None:
    ddmm = _ddmm(identity)
    return last4 + ddmm if last4 and ddmm else None


def _dob_full(identity: Identity, _last4: str | None) -> str | None:
    return _ddmmyyyy(identity)


def _pan_upper(identity: Identity, _last4: str | None) -> str | None:
    return identity.pan.strip().upper() if identity.pan else None


def _pan_lower(identity: Identity, _last4: str | None) -> str | None:
    return identity.pan.strip().lower() if identity.pan else None


@dataclass(frozen=True)
class Pattern:
    id: str
    build: Callable[[Identity, str | None], str | None]
    needs_card: bool = False  # built from one card's last four digits


# One table, so a review sees every pattern Jarvis tries. Order is the try order
# for a card with nothing remembered: the most common pattern for the issuer first.
PATTERNS: dict[str, tuple[Pattern, ...]] = {
    "hdfc": (
        Pattern("hdfc_name4_ddmm_upper", _name_ddmm(str.upper)),
        Pattern("hdfc_name4_card4_upper", _name_card4(str.upper), needs_card=True),
        Pattern("hdfc_card4_ddmm", _card4_ddmm, needs_card=True),
        Pattern("hdfc_dob_ddmmyyyy", _dob_full),
        Pattern("hdfc_pan_upper", _pan_upper),
    ),
    "icici": (
        Pattern("icici_name4_ddmm_lower", _name_ddmm(str.lower)),
        Pattern("icici_name4_card4_lower", _name_card4(str.lower), needs_card=True),
        Pattern("icici_dob_ddmmyyyy", _dob_full),
        Pattern("icici_pan_upper", _pan_upper),
    ),
    # Depository CAS statements open by the PAN (the registrars' are owner-chosen).
    "cas": (
        Pattern("cas_pan_upper", _pan_upper),
        Pattern("cas_pan_lower", _pan_lower),
    ),
}

# The Gmail DKIM institution name -> the issuer key above.
ISSUER_BY_INSTITUTION = {"HDFC Bank": "hdfc", "ICICI Bank": "icici"}


def issuer_for_institution(institution: str | None) -> str | None:
    return ISSUER_BY_INSTITUTION.get(institution or "")


def candidates(
    issuer: str,
    identity: Identity,
    *,
    last4s: tuple[str, ...] = (),
    remembered: str | None = None,
) -> list[tuple[str, str]]:
    """``(pattern_id, password)`` to try, in order, with duplicates removed.

    ``remembered`` (the id that opened this card's last statement) goes first, so
    a known card costs one attempt. A card-bound pattern is built once per
    candidate last-4 (the card's own, else each the owner listed).
    """
    table = list(PATTERNS.get(issuer, ()))
    table.sort(key=lambda pattern: pattern.id != remembered)  # stable: remembered first
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern in table:
        for last4 in last4s if pattern.needs_card else (None,):
            password = pattern.build(identity, last4)
            if password and password not in seen:
                seen.add(password)
                out.append((pattern.id, password))
    return out


def known_pattern_ids() -> frozenset[str]:
    return frozenset(pattern.id for table in PATTERNS.values() for pattern in table)
