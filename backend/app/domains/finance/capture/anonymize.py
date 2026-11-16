"""Consistent fakes for exporting real emails as test fixtures (#354).

The owner's real bank/card/merchant mail is the corpus the pipeline should be
tested against (ADR-0055 Addendum #2), but it carries account digits, names,
phone numbers, VPAs, email addresses and reference ids. :class:`Anonymizer`
replaces each of those with a fake that is **consistent across one export** (the
same card ending 2210 becomes the same fake everywhere, so duplicate alerts still
duplicate) while amounts, merchant names, dates and layout stay as they were — so
the exported emails still exercise the amount verifier and the matcher.

Pure and deterministic; it is applied to the body, subject, sender and the
stored extraction alike. It errs towards over-replacing: a name it cannot tell
from a merchant (a payee with no merchant) is replaced.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.domains.finance.capture.trust import sender_class

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+)@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)\b")
# A UPI VPA: handle with no dot (``@ybl``, ``@okhdfcbank``, ``@icici``).
_VPA_RE = re.compile(r"\b([A-Za-z0-9._\-]{2,})@([A-Za-z][A-Za-z0-9]{1,24})\b(?!\.[A-Za-z])")
_PHONE_RE = re.compile(r"(?<![\d,.])(?:\+91[\s\-]?|0)?([6-9]\d{9})(?![\d,]|\.\d)")
# Masked account/card digits (XX1234, **4321, xx3344, XXXX-XXXX-1234).
_MASKED_RE = re.compile(r"((?:[Xx*•]{2,}[\s\-]?)+)(\d{2,6})(?!\d)")
# Digits right after an account word ("card ending 2210", "A/C no. 5566").
_ACCOUNT_WORD_RE = re.compile(
    r"(?i)\b((?:ending(?:\s+with)?|card(?:\s+no\.?)?|supercard|a/c(?:\s+no\.?)?|"
    r"account(?:\s+no\.?)?|acct(?:\s+no\.?)?)[\s:#.]*)(\d{4,6})(?!\d)"
)
# References: long digit runs and mixed alphanumeric ids (UTR, RRN, order ids).
# Toll-free helplines (1800/1860 …) are the bank's, not the owner's: they stay.
_REFERENCE_RE = re.compile(
    r"(?<![\d,.])(?!18[06]0)(?=[A-Z0-9]*\d{6})([A-Z]{0,6}\d[A-Z0-9]{8,})(?![\d,]|\.\d)"
)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_SALUTATION_RE = re.compile(
    r"\b(Dear|Hi|Hello)\s+((?:[A-Z][A-Za-z.]*)(?:\s+[A-Z][A-Za-z.]*){0,3})(?=\s*[,!:\n])"
)
_GENERIC_SALUTATIONS = frozenset(
    {
        "customer",
        "card member",
        "cardmember",
        "sir",
        "madam",
        "sir/madam",
        "investor",
        "user",
        "valued customer",
        "member",
        "there",
        "team",
    }
)


class Anonymizer:
    """One export's consistent mapping from real identifiers to fakes."""

    def __init__(self, *, owner_names: Iterable[str] = (), person_names: Iterable[str] = ()):
        self._maps: dict[str, dict[str, str]] = {}
        names = {name.strip() for name in owner_names if name and len(name.strip()) >= 3}
        for full in list(names):
            names.update(part for part in full.split() if len(part) >= 3)
        self._owner = sorted(names, key=len, reverse=True)
        self._people = sorted(
            {name.strip() for name in person_names if name and len(name.strip()) >= 3},
            key=len,
            reverse=True,
        )

    # --- mapping ---------------------------------------------------------------

    def _fake(self, kind: str, original: str, make) -> str:
        table = self._maps.setdefault(kind, {})
        key = original.lower()
        if key not in table:
            table[key] = make(len(table) + 1)
        return table[key]

    def digits(self, original: str) -> str:
        """Same-length fake digits for account/card digits (consistent)."""
        width = len(original)
        return self._fake("digits", original, lambda n: str(1000 + n).rjust(width, "0")[-width:])

    def person(self, original: str) -> str:
        return self._fake("person", original, lambda n: f"Person {chr(64 + (n - 1) % 26 + 1)}")

    def reference(self, original: str) -> str:
        width = len(original)
        return self._fake(
            "ref", original, lambda n: str(900000000000 + n).rjust(width, "0")[-width:]
        )

    # --- text ------------------------------------------------------------------

    def _email(self, match: re.Match) -> str:
        domain = match.group(2)
        if sender_class(domain):
            return match.group(0)  # a bank's / merchant's own address is not personal
        return self._fake("email", match.group(0), lambda n: f"person{n}@example.com")

    def _vpa(self, match: re.Match) -> str:
        local, handle = match.group(1), match.group(2)
        fake = self._fake("vpa", local, lambda n: f"payee{n}")
        return f"{fake}@{handle}"

    def text(self, value: str | None) -> str | None:
        if not value:
            return value
        out = value
        for name in self._people:
            out = re.sub(re.escape(name), lambda m: self.person(m.group(0)), out, flags=re.I)
        for name in self._owner:
            out = re.sub(rf"\b{re.escape(name)}\b", "Owner", out, flags=re.I)
        out = _SALUTATION_RE.sub(self._salutation, out)
        out = _EMAIL_RE.sub(self._email, out)
        out = _VPA_RE.sub(self._vpa, out)
        out = _PAN_RE.sub("AAAAA0000A", out)
        out = _MASKED_RE.sub(lambda m: m.group(1) + self.digits(m.group(2)), out)
        out = _ACCOUNT_WORD_RE.sub(lambda m: m.group(1) + self.digits(m.group(2)), out)
        out = _PHONE_RE.sub(lambda m: m.group(0).replace(m.group(1), self._phone(m.group(1))), out)
        out = _REFERENCE_RE.sub(lambda m: self.reference(m.group(1)), out)
        return out

    def _phone(self, original: str) -> str:
        return self._fake("phone", original, lambda n: f"90000{n:05d}")

    def _salutation(self, match: re.Match) -> str:
        name = match.group(2)
        if name.lower() in _GENERIC_SALUTATIONS or name == "Owner":
            return match.group(0)
        return f"{match.group(1)} {self.person(name)}"

    def value(self, value: Any) -> Any:
        """Apply :meth:`text` through a JSON-shaped value (the stored extraction)."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, dict):
            out: dict = {}
            for key, item in value.items():
                if key == "account_last4" and isinstance(item, str) and item.isdigit():
                    out[key] = self.digits(item)
                elif key == "reference_id" and isinstance(item, str):
                    out[key] = self.reference(item) if re.search(r"\d", item) else item
                else:
                    out[key] = self.value(item)
            return out
        return value
