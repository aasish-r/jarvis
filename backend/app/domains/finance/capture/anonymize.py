"""Consistent fakes for exporting real emails as test fixtures (#354).

The owner's real bank/card/merchant mail is the corpus the pipeline should be
tested against (ADR-0055 Addendum #2), but it carries account digits, names,
phone numbers, VPAs, email addresses and reference ids. :class:`Anonymizer`
replaces each of those with a fake that is **consistent across one export** (the
same card ending 2210 becomes the same fake everywhere, so duplicate alerts still
duplicate) while amounts, merchant names, dates and layout stay — so the
exported emails still exercise the amount verifier and the matcher.

It errs towards over-replacing: a name it cannot tell from a merchant (a payee
with no merchant, a greeting) is replaced everywhere it appears, and a final
scrub replaces any remaining run of six or more digits (spaces and dashes
allowed) that is not a money figure, a date or a toll-free helpline.
:func:`leaks` is the export's last check: the file is refused if the owner's
name, email or any of their account last-4s survive.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.domains.finance.capture.amounts import money_figures
from app.domains.finance.capture.trust import (
    BANK_DKIM_DOMAINS,
    INVESTMENT_DKIM_DOMAINS,
    LENDER_DKIM_DOMAINS,
    MERCHANT_DKIM_DOMAINS,
    sender_class,
)

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+)@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)\b")
# A UPI VPA: handle with no dot (``@ybl``, ``@okhdfcbank``, ``@icici``).
_VPA_RE = re.compile(r"\b([A-Za-z0-9._\-]{2,})@([A-Za-z][A-Za-z0-9]{1,24})\b(?!\.[A-Za-z])")
# Phones: +91/0 prefix optional, plain or spaced/dashed (98765 43210, 987-654-3210).
_PHONE_RE = re.compile(
    r"(?<![\d,.])(?:\+91[\s\-]?|0)?([6-9]\d{4}[\s\-]?\d{5}|[6-9]\d{2}[\s\-]\d{3}[\s\-]\d{4})"
    r"(?![\d,]|\.\d)"
)
# Card / account / Aadhaar numbers written in groups (4111 1111 1111 1111, 1234-5678-9012).
_GROUPED_NUMBER_RE = re.compile(r"(?<![\d,.])\d{4}(?:[ \-]\d{4}){2,3}(?![\d,]|\.\d)")
# Masked account/card digits (XX1234, **4321, xx3344, XXXX-XXXX-1234).
_MASKED_RE = re.compile(r"((?:[Xx*•]{2,}[\s\-]?)+)(\d{2,6})(?!\d)")
# Digits right after an account word ("card ending 2210", "A/C no. 5566").
_ACCOUNT_WORD_RE = re.compile(
    r"(?i)\b((?:ending(?:\s+(?:with|in))?|card(?:\s+no\.?)?|supercard|a/c(?:\s+no\.?)?|"
    r"account(?:\s+no\.?)?|acct(?:\s+no\.?)?)[\s:#.]*)(\d{4,6})(?!\d)"
)
# A single mask letter before four digits ("card x1234").
_SINGLE_X_RE = re.compile(r"(?<![A-Za-z0-9])([xX*])(\d{4})(?!\d)")
# Where a person's name follows in bank text: after a VPA, in a NEFT/IMPS/RTGS
# narration, after "Beneficiary:", "Transfer(red) to" or "for".
_NAME = r"([A-Z][A-Za-z.'&]*(?:\s+[A-Z][A-Za-z.'&]*){0,3})"
_NAME_CUES = (
    re.compile(r"\bVPA\s+\S+@\S+\s+" + _NAME),
    re.compile(
        r"\b(?:NEFT|IMPS|RTGS)\b(?:[\s\-/:]+(?:to|from|by|cr|dr)\b)?[\s\-/:]+"
        r"(?:[A-Z]{4}0[A-Z0-9]{6}[\s\-/:]+)?" + _NAME
    ),
    re.compile(r"(?i:\bbeneficiary)\s*(?:name)?\s*[:\-]\s*" + _NAME),
    re.compile(r"(?i:\btransfer(?:red)?\s+to)\s+" + _NAME),
    re.compile(r"(?i:\bfor)\s+" + _NAME),
)
_NOT_NAME_WORDS = frozenset(
    {
        "rs",
        "inr",
        "your",
        "the",
        "a",
        "an",
        "bank",
        "card",
        "credit",
        "debit",
        "account",
        "upi",
        "neft",
        "imps",
        "rtgs",
        "ref",
        "on",
        "at",
        "of",
        "to",
        "from",
        "by",
        "dear",
        "customer",
        "using",
        "more",
        "any",
        "details",
        "help",
        "queries",
        "transaction",
        "txn",
        "payment",
        "amount",
        "this",
        "our",
        "you",
        "a/c",
        "info",
        "date",
        "cr",
        "dr",
    }
)
# Identifiers after a label: customer ID / CRN / IMPS / reference / order / txn ids.
_LABELLED_ID_RE = re.compile(
    r"(?i)\b((?:cust(?:omer)?\s*id|crn|imps(?:\s*ref)?|utr|rrn|ref(?:erence)?(?:\s*(?:no|number))?"
    r"|order(?:\s*(?:id|no|number))?|txn\s*id|transaction\s*id|invoice(?:\s*no)?|loan\s+account)"
    r"\.?\s*[:#.\-]*\s*)([A-Z0-9][A-Z0-9\-]{4,})",
)
# References: long digit runs and mixed alphanumeric ids (UTR, RRN, order ids).
# Toll-free helplines (1800/1860 …) are the bank's, not the owner's: they stay.
_REFERENCE_RE = re.compile(
    r"(?<![\d,.])(?!18[06]0)(?=[A-Z0-9]*\d{6})([A-Z]{0,6}\d[A-Z0-9]{8,})(?![\d,]|\.\d)"
)
_PAN_RE = re.compile(r"\b[A-Za-z]{5}\d{4}[A-Za-z]\b")
_SALUTATION_RE = re.compile(
    r"\b(Dear|Hi|Hello|Hey)\s+((?:[A-Z][A-Za-z.']*)(?:\s+[A-Z][A-Za-z.']*){0,3})\b(?=\s*[,!:\n])"
)
_DIGIT_RUN_RE = re.compile(r"(?<![\w.,])\d(?:[ \-]?\d){5,}(?![\w,]|\.\d)")
_DATE_RE = re.compile(r"(?<!\d)\d{1,4}[\-/]\d{1,2}[\-/]\d{2,4}(?!\d)")
_HELPLINE_RE = re.compile(r"^18[06]0")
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
        "owner",
    }
)


class Anonymizer:
    """One export's consistent mapping from real identifiers to fakes."""

    def __init__(
        self,
        *,
        owner_names: Iterable[str] = (),
        person_names: Iterable[str] = (),
        avoid_digits: Iterable[str] = (),
    ):
        self._maps: dict[str, dict[str, str]] = {}
        self._fakes: set[str] = set()
        self._avoid = {digits for digits in avoid_digits if digits}
        names = {name.strip() for name in owner_names if name and len(name.strip()) >= 3}
        for full in list(names):
            names.update(part for part in full.split() if len(part) >= 3)
        self._owner = sorted(names, key=len, reverse=True)
        self._people = {name.strip() for name in person_names if name and len(name.strip()) >= 3}

    # --- mapping ---------------------------------------------------------------

    def _fake(self, kind: str, original: str, make) -> str:
        table = self._maps.setdefault(kind, {})
        key = original.lower()
        if key not in table:
            n = len(table) + 1
            fake = make(n)
            while fake in self._avoid or (fake in self._fakes and fake != original):
                n += 1000
                fake = make(n)
            table[key] = fake
            self._fakes.add(fake)
        return table[key]

    def digits(self, original: str) -> str:
        """Same-length fake digits for account/card digits (consistent)."""
        width = len(original)
        return self._fake("digits", original, lambda n: str(1000 + n).rjust(width, "0")[-width:])

    def person(self, original: str) -> str:
        return self._fake(
            "person",
            " ".join(original.split()),
            lambda n: f"Person {chr(64 + (n - 1) % 26 + 1)}{'' if n <= 26 else n}",
        )

    def reference(self, original: str) -> str:
        digits_only = re.sub(r"[\s\-]", "", original)
        width = len(digits_only)
        return self._fake(
            "ref", digits_only, lambda n: str(900000000000 + n).rjust(width, "0")[-width:]
        )

    def _phone(self, original: str) -> str:
        return self._fake("phone", re.sub(r"[\s\-]", "", original), lambda n: f"90000{n:05d}")

    # --- text ------------------------------------------------------------------

    def _email(self, match: re.Match) -> str:
        domain = match.group(2)
        if sender_class(domain):
            return match.group(0)  # a bank's / merchant's own address is not personal
        return self._fake("email", match.group(0), lambda n: f"person{n}@example.com")

    def _vpa(self, match: re.Match) -> str:
        fake = self._fake("vpa", match.group(1), lambda n: f"payee{n}")
        return f"{fake}@{match.group(2)}"

    def learn_names(self, value: str | None) -> None:
        """Remember names (greetings, payees in narrations) to replace them everywhere."""
        for match in _SALUTATION_RE.finditer(value or ""):
            name = match.group(2).strip()
            if name.lower() not in _GENERIC_SALUTATIONS:
                self._people.add(name)
        for cue in _NAME_CUES:
            for match in cue.finditer(value or ""):
                name = _clean_name(match.group(1))
                if name:
                    self._people.add(name)

    def _scrub(self, text: str) -> str:
        money = [(figure.start, figure.end) for figure in money_figures(text)]
        money += [(match.start(), match.end()) for match in _DATE_RE.finditer(text)]

        def replace(match: re.Match) -> str:
            raw = match.group(0)
            if raw in self._fakes or _HELPLINE_RE.match(raw):
                return raw
            if any(start < match.end() and match.start() < end for start, end in money):
                return raw
            return self.reference(raw)

        return _DIGIT_RUN_RE.sub(replace, text)

    def text(self, value: str | None) -> str | None:
        if not value:
            return value
        out = value
        self.learn_names(out)
        for name in sorted(self._people, key=len, reverse=True):
            out = re.sub(
                rf"(?<!\w){re.escape(name)}(?!\w)",
                lambda m: self.person(m.group(0)),
                out,
                flags=re.I,
            )
        for name in self._owner:
            out = re.sub(rf"\b{re.escape(name)}\b", "Owner", out, flags=re.I)
        out = _EMAIL_RE.sub(self._email, out)
        out = _VPA_RE.sub(self._vpa, out)
        out = _PAN_RE.sub("AAAAA0000A", out)
        out = _GROUPED_NUMBER_RE.sub(lambda m: self.reference(m.group(0)), out)
        out = _MASKED_RE.sub(lambda m: m.group(1) + self.digits(m.group(2)), out)
        out = _ACCOUNT_WORD_RE.sub(lambda m: m.group(1) + self.digits(m.group(2)), out)
        out = _SINGLE_X_RE.sub(lambda m: m.group(1) + self.digits(m.group(2)), out)
        out = _PHONE_RE.sub(lambda m: m.group(0).replace(m.group(1), self._phone(m.group(1))), out)
        out = _LABELLED_ID_RE.sub(lambda m: m.group(1) + self.identifier(m.group(2)), out)
        out = _REFERENCE_RE.sub(lambda m: self.identifier(m.group(1)), out)
        return self._scrub(out)

    def identifier(self, value: str) -> str:
        """One fake per reference/id, the same wherever it appears (body or reading)."""
        if value in self._fakes or not re.search(r"\d", value):
            return value
        if re.fullmatch(r"[\d\s\-]+", value):
            return self.reference(value)
        return self._fake("id", value, lambda n: f"ID{n:06d}")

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
                    out[key] = self.identifier(item.strip())
                else:
                    out[key] = self.value(item)
            return out
        return value


def _clean_name(raw: str) -> str | None:
    """A captured name without leading/trailing non-name words; ``None`` if none left."""
    words = raw.split()
    while words and words[0].lower().strip(".") in _NOT_NAME_WORDS:
        words.pop(0)
    while words and words[-1].lower().strip(".") in _NOT_NAME_WORDS:
        words.pop()
    name = " ".join(words).strip(" .")
    if len(name) < 3 or any(word.lower().strip(".") in _NOT_NAME_WORDS for word in words):
        return None
    if institution_known(name):
        return None
    return name


def institution_known(name: str) -> bool:
    """A bank, platform or merchant name is not a person."""
    lowered = name.lower()
    tables = (
        BANK_DKIM_DOMAINS,
        INVESTMENT_DKIM_DOMAINS,
        MERCHANT_DKIM_DOMAINS,
        LENDER_DKIM_DOMAINS,
    )
    return any(
        institution.lower() in lowered or lowered in institution.lower()
        for table in tables
        for institution in table.values()
    )


def leaks(
    text: str, *, owner_name: str | None, owner_email: str | None, last4s: Iterable[str]
) -> list[str]:
    """What identifying the export still contains (kinds only, never values)."""
    found: list[str] = []
    lowered = text.lower()
    for part in (owner_name or "").split():
        if len(part) >= 3 and re.search(rf"\b{re.escape(part.lower())}\b", lowered):
            found.append("owner_name")
            break
    if owner_email and owner_email.lower() in lowered:
        found.append("owner_email")
    without_money = text
    for figure in sorted(money_figures(text), key=lambda f: f.start, reverse=True):
        without_money = without_money[: figure.start] + " " + without_money[figure.end :]
    for last4 in last4s:
        if last4 and re.search(rf"(?<!\d){re.escape(last4)}(?!\d)", without_money):
            found.append("account_last4")
            break
    return found
