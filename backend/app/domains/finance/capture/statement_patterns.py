"""Statement password patterns, derived in memory from the Statement identity (#528).

**Legacy (#543).** Capture no longer tries these: the statement unlock resolver
(``unlock``) builds passwords from :data:`recipes.SEED` (re-exported here as
:data:`SEED`, same ids and order) and the owner's private facts. This module stays
only for its remaining importers (``statement_identity``, the institution-to-key
maps and ``normalise_account``) until #543's clean-up removes them.

Card issuers lock a statement PDF with a password built from details the owner
already knows: the first letters of the name plus the day and month of birth, the
card's last four digits, the PAN. Each issuer has a small table of those known
patterns here, one **id** per pattern. Capture tries the derived candidates
against a PDF in memory; only the id of the one that opened it is ever stored
(per card account), never the derived password and never an identity field.

Loan reports (#541) work the same way through a second table keyed by lender
(:data:`LENDER_PATTERNS`), whose patterns may also use the owner's mobile number
and the loan account number. A lender with no table falls back to
:data:`FALLBACK_PATTERNS`, the common formats Indian lenders use.

Pure: no I/O, no logging. The identity never leaves this module's callers except
as candidate passwords handed straight to ``cas_pdf.open_statement``.

**For the loan reader (#541 T10).** Two calls, both pure::

    lender = lender_for_institution(trust.institution_for_domain(record.dkim_domain))
    tries = loan_candidates(lender, identity, account_ref=report.account_ref,
                            remembered=account.statement_pattern_id)
    pdf = cas_pdf.open_statement(data, tries)  # opened_with is the pattern id

``lender`` may be ``None`` (fallback only). Store ``pdf.opened_with`` as the loan
account's ``statement_pattern_id`` only when it is in :func:`known_pattern_ids`.
The owner's own typed password for the loan is
``statement_identity.statement_password(account, user_id)``, set through
``statement_identity.set_statement_password`` (cards and loans).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from app.domains.finance.capture.recipes import SEED  # noqa: E402,F401 - the re-export

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
LAST4_RE = re.compile(r"^[0-9]{4}$")
MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")  # an Indian mobile, without +91
FALLBACK_MAX = 20


@dataclass(frozen=True)
class Identity:
    """What the owner entered. ``repr`` hides everything: it can never reach a log."""

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    pan: str | None = None
    card_last4s: tuple[str, ...] = field(default_factory=tuple)
    mobile: str | None = None  # ten digits, no country code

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


def _upper(value: str) -> str:
    return value.upper()


def _lower(value: str) -> str:
    return value.lower()


# --- Loan builders: ``(identity, account) -> password | None`` ------------------
# ``account`` is the normalised loan account (:func:`normalise_account`). A builder
# returns ``None`` whenever any input it needs is missing: never a partial string.


def _mobile(identity: Identity) -> str | None:
    return identity.mobile if identity.mobile and MOBILE_RE.match(identity.mobile) else None


def _loan_dob_full(identity: Identity, _account: LoanAccount | None) -> str | None:
    return _ddmmyyyy(identity)


def _loan_dob_slashed(identity: Identity, _account: LoanAccount | None) -> str | None:
    dob = identity.date_of_birth
    return f"{dob.day:02d}/{dob.month:02d}/{dob.year:04d}" if dob else None


def _loan_mobile(identity: Identity, _account: LoanAccount | None) -> str | None:
    return _mobile(identity)


def _loan_dob_mobile4(identity: Identity, _account: LoanAccount | None) -> str | None:
    dob, mobile = _ddmmyyyy(identity), _mobile(identity)
    return dob + mobile[-4:] if dob and mobile else None


def _loan_pan(case: Callable[[str], str]) -> Callable[[Identity, LoanAccount | None], str | None]:
    def build(identity: Identity, _account: LoanAccount | None) -> str | None:
        pan = (identity.pan or "").strip()
        return case(pan) if PAN_RE.match(pan.upper()) else None

    return build


def _loan_name_ddmm(
    case: Callable[[str], str],
) -> Callable[[Identity, LoanAccount | None], str | None]:
    def build(identity: Identity, _account: LoanAccount | None) -> str | None:
        name, ddmm = _name4(identity), _ddmm(identity)
        return case(name) + ddmm if name and ddmm else None

    return build


def _loan_name4_yyyy(identity: Identity, _account: LoanAccount | None) -> str | None:
    name, dob = _name4(identity), identity.date_of_birth
    return name.upper() + f"{dob.year:04d}" if name and dob else None


def _loan_name5_ddmmyyyy(identity: Identity, _account: LoanAccount | None) -> str | None:
    letters = _letters(identity.first_name)
    if len(letters) < 5:
        letters += _letters(identity.last_name)
    dob = _ddmmyyyy(identity)
    return letters[:5].upper() + dob if len(letters) >= 5 and dob else None


def _loan_account_full(identity: Identity, account: LoanAccount | None) -> str | None:
    return account.full if account else None


def _loan_account_last(count: int) -> Callable[[Identity, LoanAccount | None], str | None]:
    def build(identity: Identity, account: LoanAccount | None) -> str | None:
        digits = account.digits if account else ""
        return digits[-count:] if len(digits) >= count else None

    return build


@dataclass(frozen=True)
class LoanAccount:
    """A lender's loan account number, normalised. ``repr`` hides it."""

    full: str | None  # the whole number (letters kept, upper case); None when masked
    digits: str  # its trailing digits (a masked "XXXX1234" still gives "1234")

    def __repr__(self) -> str:  # pragma: no cover - the point is that nothing shows
        return "LoanAccount(<hidden>)"

    __str__ = __repr__


_MASKED_RE = re.compile(r"^[Xx*•]{2,}")


def normalise_account(value: str | None) -> LoanAccount | None:
    """The loan account number as patterns use it, or ``None`` when it has no digits.

    Spaces, dashes and slashes are dropped. A masked number (``XXXX1234``) keeps only
    its visible trailing digits: the full-number pattern needs the real thing.
    """
    raw = re.sub(r"[\s\-/]", "", value or "")
    if not raw:
        return None
    masked = bool(_MASKED_RE.match(raw))
    visible = _MASKED_RE.sub("", raw)
    trailing = re.search(r"[0-9]+$", visible)
    digits = trailing.group(0) if trailing else ""
    if not digits:
        return None
    full = None if masked or not re.fullmatch(r"[A-Za-z0-9]+", visible) else visible.upper()
    return LoanAccount(full=full, digits=digits)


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

# The Gmail DKIM institution name -> the issuer key above: which seed formats a card
# statement tries first. It no longer decides which mail card capture reads (#543: any
# bank on ``trust.BANK_DKIM_DOMAINS``); a bank missing here simply has no seed, and the
# unlock resolver researches its format. Lenders live in LENDER_BY_INSTITUTION below.
ISSUER_BY_INSTITUTION = {"HDFC Bank": "hdfc", "ICICI Bank": "icici"}


def issuer_for_institution(institution: str | None) -> str | None:
    return ISSUER_BY_INSTITUTION.get(institution or "")


# --- Loan reports (#541) --------------------------------------------------------


@dataclass(frozen=True)
class LoanPattern:
    id: str
    build: Callable[[Identity, LoanAccount | None], str | None]


# Per-lender tables: only formats a lender itself documents (its site or its
# statement email), each cited beside it. Order is the try order. Lenders with no
# documented, derivable format have no table and use FALLBACK_PATTERNS only:
#   HDFC Bank: its statement PDFs open with the numeric Customer ID, which the
#     identity does not hold (https://www.hdfc.bank.in/need-help/net-banking-faqs).
#   SBI, Kotak, Tata Capital, Aditya Birla Capital, LIC Housing Finance, Mahindra
#     Finance, L&T Finance, IIFL, Muthoot: no format on the lender's own site as of
#     Nov 2026; only third-party guides, which feed the fallback.
LENDER_PATTERNS: dict[str, tuple[LoanPattern, ...]] = {
    "bajaj": (
        # "The password is typically your Date of Birth in the DD/MM/YYYY format"
        # https://www.bajajfinserv.in/how-to-download-account-statement-from-bajaj-finserv
        # "your registered mobile number or date of birth (DDMMYYYY)"
        # https://www.bajajfinserv.in/download-secured-loan-statement
        LoanPattern("bajaj_dob_ddmmyyyy", _loan_dob_full),
        LoanPattern("bajaj_mobile", _loan_mobile),
        LoanPattern("bajaj_dob_slashed", _loan_dob_slashed),
    ),
    "icici": (
        # "first four letters of the account title ... DDMM", lower case (suji0501)
        # https://help.icicibank.com/Phone-Bank-FAQ/909216713/What-is-the-password-to-open-my-e-statement.htm
        LoanPattern("icici_loan_name4_ddmm_lower", _loan_name_ddmm(_lower)),
        # Some ICICI statements open with the full account number instead (same page).
        LoanPattern("icici_loan_account", _loan_account_full),
    ),
    "axis": (
        # Four letters of the name in upper case + DDMM of birth (or the customer ID)
        # https://application.axis.bank.in/webforms/axis-support/sub-issues/Cards-Credit-statement-5.aspx
        LoanPattern("axis_loan_name4_ddmm_upper", _loan_name_ddmm(_upper)),
    ),
}

# The common formats across Indian lenders, tried when the lender has no table and
# after the lender's own table otherwise. Bounded (FALLBACK_MAX) and deduplicated by
# password in loan_candidates. Third-party guides, cited for the format only:
#   DOB / PAN / name4+DDMM / account number: https://easemoney.in/bank-statement-password-list/
#   DOB DDMMYYYY + mobile last 4 (L&T): https://www.loansjagat.com/banking/lnt-finance-loan-statement
#   name4 + birth year (HDFC guides): https://www.fibe.in/blogs/download-hdfc-bank-statement
#   name5 + DDMMYYYY (SBI): https://www.taxheal.com/?p=128773
#   account last 4 (Kotak): https://www.loansjagat.com/banking/kotak-bank-statement-password
FALLBACK_PATTERNS: tuple[LoanPattern, ...] = (
    LoanPattern("loan_dob_ddmmyyyy", _loan_dob_full),
    LoanPattern("loan_pan_upper", _loan_pan(_upper)),
    LoanPattern("loan_name4_ddmm_upper", _loan_name_ddmm(_upper)),
    LoanPattern("loan_name4_ddmm_lower", _loan_name_ddmm(_lower)),
    LoanPattern("loan_mobile", _loan_mobile),
    LoanPattern("loan_account", _loan_account_full),
    LoanPattern("loan_account_last4", _loan_account_last(4)),
    LoanPattern("loan_dob_mobile4", _loan_dob_mobile4),
    LoanPattern("loan_name4_yyyy_upper", _loan_name4_yyyy),
    LoanPattern("loan_name5_ddmmyyyy_upper", _loan_name5_ddmmyyyy),
    LoanPattern("loan_pan_lower", _loan_pan(_lower)),
    LoanPattern("loan_account_last5", _loan_account_last(5)),
    LoanPattern("loan_account_last6", _loan_account_last(6)),
)
assert len(FALLBACK_PATTERNS) <= FALLBACK_MAX  # noqa: S101 - a table invariant

# The Gmail DKIM institution name (``trust.py``) -> the lender key above. The key is
# also ``finance_loan_reports.lender``. A lender here may have no table yet.
LENDER_BY_INSTITUTION = {
    "Bajaj Finserv": "bajaj",
    "HDFC Bank": "hdfc",
    "ICICI Bank": "icici",
    "SBI": "sbi",
    "Axis Bank": "axis",
    "Kotak Mahindra Bank": "kotak",
    "Tata Capital": "tata_capital",
    "Aditya Birla Capital": "aditya_birla",
    "LIC Housing Finance": "lic_hfl",
    "Mahindra Finance": "mahindra",
    "L&T Finance": "lt_finance",
    "IIFL Finance": "iifl",
    "Muthoot Finance": "muthoot",
}


def lender_for_institution(institution: str | None) -> str | None:
    return LENDER_BY_INSTITUTION.get(institution or "")


def loan_candidates(
    lender: str | None,
    identity: Identity | None,
    *,
    account_ref: str | None = None,
    remembered: str | None = None,
) -> list[tuple[str, str]]:
    """``(pattern_id, password)`` to try on a locked loan report, in order, deduplicated.

    The remembered pattern id (the one that opened this loan's last report) first,
    then the lender's own table, then :data:`FALLBACK_PATTERNS`. ``account_ref`` is
    the loan account number as the report or mail names it (masked is fine); without
    it the account-based patterns yield nothing. With no identity, only the
    account-based patterns can produce a password.
    """
    identity = identity or Identity()
    account = normalise_account(account_ref)
    table = [*LENDER_PATTERNS.get(lender or "", ()), *FALLBACK_PATTERNS]
    table.sort(key=lambda pattern: pattern.id != remembered)  # stable: remembered first
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern in table:
        password = pattern.build(identity, account)
        if password and password not in seen:
            seen.add(password)
            out.append((pattern.id, password))
    return out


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
    """Every pattern id Jarvis may remember: card, CAS, lender and fallback."""
    ids = {pattern.id for table in PATTERNS.values() for pattern in table}
    ids |= {pattern.id for table in LENDER_PATTERNS.values() for pattern in table}
    ids |= {pattern.id for pattern in FALLBACK_PATTERNS}
    return frozenset(ids)
