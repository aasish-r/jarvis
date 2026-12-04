"""Own money (#355): self-transfers, card-bill payments and investment platforms.

Deterministic rules decide a verified alert's type **before** the model's guess
is trusted; the model's type stands only when no rule fires. An owner's payee
rule with a type wins over all of these, and a ``user_edited`` row is never
re-typed or merged.

:func:`classify` (pure) reads one leg — debit or credit, on which account, to or
from whom — first rule wins:

1. **Another own account named** — the payee/narration shows one of the owner's
   other accounts' last-4 in a masked context (``A/c XX1002``) → ``transfer``
   with ``counter_account_id`` set. When that account is ``investment`` kind the
   money is invested instead (a debit ``investment``, a credit a redemption; the
   counterparty is the account, ``counter_account_id`` still points at it), never
   moved: the owner sends money there to invest it (tracker #3).
2. **Wallet load** — a bank or card debit that recharges a FASTag ("FASTAG RECHARGE
   PAYTM") or loads a prepaid wallet ("PAYTM WALLET ADD MONEY", "Amazon Pay balance")
   the owner tracks →
   ``transfer`` into that wallet (counter = the tag its vehicle / issuer names, else
   their only tag). The money is spent when the wallet spends it (a toll), so the
   load must not count too. With no live wallet of that sort the wallet's spends are
   never seen and the load stays spending. The issuer's "your tag was recharged"
   alert (a credit on the wallet) is the other leg.
3. **Card bill** (a bank debit) — the payee names CRED, or a card issuer with
   credit-card wording ("ICICI BANK CREDIT CARD", "CC PAYMENT", "SuperCard") →
   ``transfer``, counter = that card when one is known. A named issuer with no
   card of the owner's stages ``card_unknown`` ("Paying your … card?").
4. **Card payment received** (a credit on a card) — "payment … received" wording
   and no refund/reversal → ``transfer``: the other leg of a card bill.
5. **Investment platform** — the payee is on ``investments.INVESTMENT_PLATFORMS``:
   a debit is ``investment`` (counterparty = the platform), a credit from one is
   a **redemption**: ``income`` tagged ``redemption`` (Came in, never Spent).
6. **The owner's own name** (``User.name``; first name + surname or its initial,
   case/spacing tolerant, a stranger with the same first name does not match) →
   ``transfer`` (invested, as in 1, for an ``investment`` account) when the alert
   names another own account, else it stages ``self_transfer_unpaired`` ("Moved to
   your own account?") until its other leg pairs.
7. **Loan payment** (#541, checked first on a bank or card debit) — the debit names
   one live ``loan`` account: its last-4 next to "loan"/"EMI", or, for a non-bank
   lender, its institution or newest report's ``lender_name`` (compacted, 6+ chars)
   in the payee, UPI handle or body → ``transfer`` into that loan, which lowers its
   outstanding (:func:`outstanding_after`). No lender is named in code. With no such
   loan, or two, the row stays as it was.
8. **Moved wording** — "Transfer to payee Car", "Card payment to ...": no own account
   named, so the row stays an expense but asks "spending or money moved?".

:func:`pair` then merges the two legs of one move into **one** row: a debit on
one own account and a credit of the same amount on another within
:data:`PAIR_DAYS`, both typed ``transfer``. The debit row is kept (with
``counter_account_id``); the credit's evidence moves onto it and the credit row
is soft-deleted — so ``moved_minor`` counts the move once. Either leg may arrive
first, and a re-sync never re-books. Pairing answers the type questions
(``ANSWERED_BY_PAIR``) and nothing else: a not-yet-confirmed account keeps asking.

:func:`backfill_once` runs both over rows booked before this shipped, once per
owner (an ``finance_import_cursors`` marker), from the extraction pass.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.domains.finance import service as finance_service
from app.domains.finance.capture import cashback, fastag, hygiene, investments, pipeline, verify
from app.domains.finance.capture.accounts import institution_key, same_institution
from app.domains.finance.capture.candidate import ParsedCandidate, normalize_merchant
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.capture.trust import BANK_DKIM_DOMAINS
from app.domains.finance.models import FAMILY, FinanceAccount, FinanceTransaction
from app.domains.finance.money import format_inr

logger = logging.getLogger(__name__)

PAIR_DAYS = 3
SELF_UNPAIRED = "self_transfer_unpaired"
CARD_UNKNOWN = "card_unknown"
OWN_REASONS = frozenset({SELF_UNPAIRED, CARD_UNKNOWN})
_TYPE_REASONS = frozenset({verify.LOW_CONFIDENCE, verify.TYPE_UNCLEAR, verify.TYPE_CONFLICT})
# A leg may pair only while every open reason is one pairing can live with.
PAIRABLE = _TYPE_REASONS | OWN_REASONS | {verify.NEW_ACCOUNT}
# ... and pairing answers all of them except whose account it is.
ANSWERED_BY_PAIR = _TYPE_REASONS | OWN_REASONS
REDEMPTION_TAG = "redemption"
BACKFILL_SOURCE = "flow-backfill"
# Bumped when a rule is added: the next pass re-runs the rules over the ledger once.
# v2: wallet loads (FASTag recharges) are transfers into the tag.
BACKFILL_VERSION = "own-money-v2"
LOAN_BACKFILL_SOURCE = "loan-payment-backfill"
LOAN_BACKFILL_VERSION = "loan-payment-v1"
_PAIR_NOTE = "The other side of a move between your accounts."


# --- Names --------------------------------------------------------------------

_HONORIFICS = frozenset({"mr", "mrs", "ms", "miss", "dr", "shri", "sri", "smt", "kumari"})
# Rail and channel words around a name in a narration ("IMPS-AASISH-HDFC").
_CHANNEL_WORDS = frozenset(
    {
        "upi", "neft", "imps", "rtgs", "ach", "nach", "to", "from", "by", "trf", "transfer",
        "fund", "funds", "ac", "acct", "account", "ref", "no", "cr", "dr", "p2a", "p2p",
        "mob", "ib", "mb", "net", "banking", "bank", "payment", "sent", "received", "towards",
        "credit", "debit", "self", "own", "xx",
        "neokred",  # a prepaid / UPI rail wrapper ("neokred.3809-…@equitas Name")
    }
)  # fmt: skip
_BANK_WORDS = frozenset(
    token for name in BANK_DKIM_DOMAINS.values() for token in institution_key(name).split()
)


def _name_tokens(text: str | None) -> list[str]:
    lowered = re.sub(r"@[a-z0-9.\-]+", " ", (text or "").lower())  # VPA handles
    return [token for token in re.split(r"[^a-z]+", lowered) if token and token not in _HONORIFICS]


def is_own_name(payee: str | None, owner_name: str | None) -> bool:
    """The payee is the owner: full name (any order, or run together), first name
    + the initial of another of their names, or the first name alone among rail
    words. "Aasish Kumar" is not "Aasish Rampalli"."""
    owner = _name_tokens(owner_name)
    if not owner or len(owner[0]) < 3:
        return False
    tokens = _name_tokens(payee)
    if not tokens:
        return False
    names = [t for t in tokens if t not in _CHANNEL_WORDS and t not in _BANK_WORDS]
    if not names:
        return "self" in tokens  # "NEFT-SELF", "To Self"
    first, rest = owner[0], owner[1:]
    if rest and (
        "".join(owner) in tokens
        or "".join(rest) + first in tokens  # "RAMPALLIAASISH"
        or all(token in tokens for token in owner)
    ):
        return True
    if first not in names:
        return False
    index = names.index(first)
    neighbours = names[max(index - 1, 0) : index] + names[index + 1 : index + 2]
    initials = {token[0] for token in rest}
    if any(len(token) == 1 and token in initials for token in neighbours):
        return True
    return names == [first]


# --- Cards and accounts -------------------------------------------------------

_CRED_RE = re.compile(r"\bcred\b|\bdreamplug\b")
# Bill wording on its own is enough; a bare card noun ("cc", "credit card") counts only next
# to an issuer, so merchants such as "CC Avenue" or "Credit Card Cafe" stay spending.
_CARD_WORDS_RE = re.compile(
    r"\b(?:credit ?card|creditcard|cc|card) (?:payment|bill|pymt|dues?)\b|\bsupercard\b"
)
_CARD_NOUN_RE = re.compile(r"\bcredit ?card\b|\bcreditcard\b|\bcc\b")
_CARDS_RE = re.compile(r"\bcards?\b")
_DEBIT_CARD_RE = re.compile(r"\bdebit card\b")
_PAYMENT_RECEIVED_RE = re.compile(
    # Within one sentence: a period ends it only when a space follows ("Rs.15,000.00").
    r"\bpayment\b(?:(?!\.\s)[^\n]){0,80}?\b(?:received|credited|successful|posted)\b"
    r"|\breceived\b(?:(?!\.\s)[^\n]){0,40}?\bpayment\b|thank you for (?:the |your )?payment",
    re.IGNORECASE,
)
_REFUND_RE = re.compile(r"\brefund|\brevers|\bcashback\b|\bchargeback\b", re.IGNORECASE)
_ISSUERS: tuple[tuple[str, str], ...] = tuple(
    sorted(
        {(institution_key(name), name) for name in BANK_DKIM_DOMAINS.values()}
        | {("amex", "American Express")},
        key=lambda pair: -len(pair[0]),
    )
)
# A card issuer's short name glued to "card(s)": the card desk a biller pays
# ("BILLDESK*HDFCCARDS", "SBICARD PAYMENT"). Curated: "post cards" is a shop.
_CARD_BILLER_RE = re.compile(
    r"\b(hdfc|icici|sbi|axis|kotak|amex|rbl|hsbc|indusind|idfc|yes|citi|bob|federal|au)"
    r"\s?cards?\b"
)


def names_last4(text: str | None, last4: str | None) -> bool:
    """``last4`` shown as an account/card number in ``text`` (masked or labelled)."""
    if not text or not last4 or not last4.isdigit():
        return False
    pattern = (
        r"(?:[x*•]{2,}[\s\-]*|\b(?:a/?c|acct|account|card|supercard|cc|ending)\b"
        rf"[\s:.#\-]*(?:no\.?\s*)?(?:[x*•][\s\-]*)*)(?<!\d){last4}(?!\d)"
    )
    return re.search(pattern, text, re.IGNORECASE) is not None


def _issuer(normalized: str) -> str | None:
    for key, name in _ISSUERS:
        if key and re.search(rf"\b{re.escape(key)}\b", normalized):
            return name
    return None


def says_payment_received(body: str | None) -> bool:
    """A card alert saying a payment reached the card (never a refund)."""
    return bool(_PAYMENT_RECEIVED_RE.search(body or "")) and not _REFUND_RE.search(body or "")


@dataclass(frozen=True)
class Flow:
    """What a deterministic rule says one leg is."""

    # own_account | wallet_load | loan_payment | card_bill | card_payment | investment
    # | redemption | self_name | moved_wording | cash_withdrawal
    rule: str
    booking_type: str
    counterparty: str | None = None
    counter_account_id: str | None = None
    tag: str | None = None
    stage_reason: str | None = None
    issuer: str | None = None


def _card_bill(normalized: str, body: str, others: list[FinanceAccount]) -> Flow | None:
    if _DEBIT_CARD_RE.search(normalized):
        return None
    via_cred = bool(_CRED_RE.search(normalized))
    issuer = _issuer(normalized)
    # A biller's name for the issuer's card desk: "BILLDESK*HDFCCARDS", "SBICARD".
    biller = _CARD_BILLER_RE.search(normalized)
    if biller is not None:
        issuer = _issuer(f"{biller.group(1)} card") or issuer
    worded = (
        bool(_CARD_WORDS_RE.search(normalized))
        or biller is not None
        or bool(issuer and (_CARDS_RE.search(normalized) or _CARD_NOUN_RE.search(normalized)))
    )
    if not (via_cred or worded):
        return None
    cards = [account for account in others if account.kind == "credit_card"]
    by_digits = [card for card in cards if names_last4(body, card.last4)]
    if len(by_digits) == 1:
        return Flow("card_bill", "transfer", counter_account_id=by_digits[0].id)
    if issuer and not via_cred:
        cards = [card for card in cards if same_institution(card.institution or card.name, issuer)]
    if len(cards) == 1:
        return Flow("card_bill", "transfer", counter_account_id=cards[0].id)
    if cards or via_cred:
        return Flow("card_bill", "transfer")  # one of their cards; the card's alert says which
    return Flow("card_bill", "transfer", stage_reason=CARD_UNKNOWN, issuer=issuer)


# A prepaid wallet's load wording; a bare "recharge" is a phone bill, not a load.
_WALLET_WORDS_RE = re.compile(r"\bwallet\b|\badd(?:ed)?\s+money\b|\btop\s?up\b|\bload(?:ed|ing)?\b")


def _token_in(token: str, text: str) -> bool:
    return bool(token) and re.search(rf"\b{re.escape(token)}\b", text) is not None


# Wording that loads the Amazon Pay balance without the generic wallet words:
# "Amazon Pay balance", "APAY BALANCE". A bare "AMAZON PAY" is Amazon shopping.
_AMAZON_PAY_BALANCE_RE = re.compile(r"\b(?:amazon\s*pay|a\s?pay)\s+(?:wallet\s+)?balance\b")


def _says_amazon_pay_load(raw: str) -> bool:
    """The payee (or, with no payee, the body) loads the Amazon Pay balance."""
    return bool(_AMAZON_PAY_BALANCE_RE.search(normalize_merchant(raw)))


def _wallet_load(payee_text: str, body: str, others: list[FinanceAccount]) -> Flow | None:
    """A debit that loads one of the owner's tracked wallets (rule 2, see the module).

    Only a wallet the owner has (live, never archived) makes a load a transfer:
    with no such wallet its spends are never seen, so the load stays spending.
    The payee says it ("FASTAG RECHARGE PAYTM", "PAYTM WALLET ADD MONEY"); the body
    speaks only when the alert names no payee at all.
    """
    wallets = [account for account in others if account.kind == "wallet"]
    if not wallets:
        return None
    raw = payee_text if payee_text.strip() else body
    text = normalize_merchant(raw)
    if fastag.says_recharge(raw):
        tags = [w for w in wallets if fastag.says_fastag(w.name)]
        if not tags:
            return None
        plates = fastag.vehicles_in(raw.upper()) | fastag.vehicles_in(body.upper())
        by_vehicle = [
            w
            for w in tags
            if fastag.vehicles_in(w.name or "") & plates
            or (w.last4 and any(plate.endswith(w.last4) for plate in plates))
        ]
        by_issuer = [
            w
            for w in tags
            if _token_in(institution_key(w.institution).split()[0] if w.institution else "", text)
        ]
        for narrowed in (by_vehicle, by_issuer, tags):
            if len(narrowed) == 1:
                return Flow("wallet_load", "transfer", counter_account_id=narrowed[0].id)
        return Flow("wallet_load", "transfer")  # one of their tags; its alert says which
    if _says_amazon_pay_load(raw):
        amazon = [
            w for w in wallets if "amazon pay" in normalize_merchant(f"{w.name} {w.institution}")
        ]
        if len(amazon) == 1:
            return Flow("wallet_load", "transfer", counter_account_id=amazon[0].id)
    if not _WALLET_WORDS_RE.search(text):
        return None
    named = [
        w
        for w in wallets
        if not fastag.says_fastag(w.name)
        and _token_in((institution_key(w.institution or w.name).split() or [""])[0], text)
    ]
    if len(named) == 1:
        return Flow("wallet_load", "transfer", counter_account_id=named[0].id)
    return None


# Loan payments (#541). Nothing here names a lender: a loan is found by its own digits or
# by the name the owner's loan account (or its newest report) carries.
_BANK_KEYS = frozenset(institution_key(name) for name in BANK_DKIM_DOMAINS.values())
_COMPANY_SUFFIX_RE = re.compile(r"\b(?:limited|ltd)\b\.?")
_MIN_LENDER_KEY = 6  # "bajaj" alone is a family of companies, not a lender


def _compact(text: str | None) -> str:
    """Lowercase alphanumerics only, NFKC-folded (``bajajfinservlr.ccav＠hdfcbank``)."""
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKC", text or "").lower())


def _lender_key(name: str | None) -> str:
    """A lender's compacted name minus "limited"/"ltd"; ``""`` when too short to trust."""
    folded = unicodedata.normalize("NFKC", name or "").lower()
    key = _compact(_COMPANY_SUFFIX_RE.sub(" ", folded))
    return key if len(key) >= _MIN_LENDER_KEY else ""


def _is_bank(institution: str | None) -> bool:
    key = institution_key(institution)
    return bool(key) and key in _BANK_KEYS


def _names_loan_digits(text: str, last4: str | None) -> bool:
    """The loan's last-4 next to "loan" or "EMI" ("EMI for loan a/c XX1234")."""
    if not last4 or not last4.isdigit():
        return False
    pattern = rf"\b(?:loan|emi)\b\D{{0,30}}?(?<!\d){last4}(?!\d)"
    return re.search(pattern, text, re.IGNORECASE) is not None


_NAME_ONLY_FLOOR = 10_000_00  # paise: Rs 10,000


def _big_enough_for_name_only(
    loan: FinanceAccount, loans: list[FinanceAccount], amount_minor: int | None
) -> bool:
    """A name-only payment: the lender's only live loan, and a payment-sized debit."""
    key = _lender_key(loan.institution)
    same = [
        other
        for other in loans
        if not other.is_archived and key and _lender_key(other.institution) == key
    ]
    if len(same) > 1 or not amount_minor or amount_minor <= 0:
        return False
    return amount_minor >= _NAME_ONLY_FLOOR or amount_minor * 10 >= (loan.balance_minor or 0)


def _loan_payment(
    payee_text: str,
    body: str,
    others: list[FinanceAccount],
    lender_names: dict[str, str] | None = None,
    amount_minor: int | None = None,
) -> Flow | None:
    """A debit paid to one of the owner's loans (rule 7, see the module).

    A live ``loan`` account matches when (a) the debit names its last-4 next to
    "loan"/"EMI", or (b) its lender is not a bank and the compacted payee or body
    contains the compacted institution or the newest report's ``lender_name``. A bank
    lender matches by (a) only: its name is on every alert it sends. Exactly one loan
    must match (a digit match narrows several); otherwise the row stays as it was.
    A name-only match (no digits) also needs the owner to hold exactly one live loan at
    that lender and a debit of at least 10% of its balance or ``_NAME_ONLY_FLOOR``: a
    small instalment to the same lender (an EMI card) stays as it was.
    """
    loans = [account for account in others if account.kind == "loan"]
    if not loans:
        return None
    text = unicodedata.normalize("NFKC", f"{payee_text} {body or ''}")
    compacted = _compact(text)
    by_digits = [loan for loan in loans if _names_loan_digits(text, loan.last4)]
    by_name = []
    for loan in loans:
        if _is_bank(loan.institution):
            continue
        keys = {_lender_key(loan.institution), _lender_key((lender_names or {}).get(loan.id))}
        if any(key and key in compacted for key in keys):
            by_name.append(loan)
    matched = list({loan.id: loan for loan in by_digits + by_name}.values())
    if len(matched) > 1:
        matched = by_digits
    if len(matched) != 1:
        return None
    loan = matched[0]
    if loan not in by_digits and not _big_enough_for_name_only(loan, loans, amount_minor):
        return None
    return Flow("loan_payment", "transfer", counter_account_id=matched[0].id)


async def _lender_names(
    db: AsyncSession, user_id: str, owned: list[FinanceAccount]
) -> dict[str, str]:
    """Each loan's ``lender_name`` from its newest ``ok`` report."""
    loan_ids = [account.id for account in owned if account.kind == "loan"]
    if not loan_ids:
        return {}
    result = await db.execute(
        select(FinanceLoanReport)
        .where(
            FinanceLoanReport.user_id == user_id,
            FinanceLoanReport.account_id.in_(loan_ids),
            FinanceLoanReport.status == "ok",
            FinanceLoanReport.lender_name.is_not(None),
        )
        .order_by(
            FinanceLoanReport.as_of.desc().nulls_last(),
            FinanceLoanReport.received_at.desc().nulls_last(),
        )
    )
    names: dict[str, str] = {}
    for report in result.scalars().all():
        names.setdefault(report.account_id, report.lender_name)
    return names


def outstanding_after(
    balance_minor: int, balance_as_of: datetime | None, paid_on: date | None, amount_minor: int
) -> int:
    """The loan's outstanding once a payment is counted (pure).

    Never below 0. A payment dated on or before the day the balance was last stated is
    already in that balance (a newer report includes it), so it changes nothing; a
    payment after that day, or a balance with no date, lowers it.
    """
    if amount_minor <= 0:
        return balance_minor
    if balance_as_of is not None and paid_on is not None and paid_on <= balance_as_of.date():
        return balance_minor
    return max(0, balance_minor - amount_minor)


async def _lower_outstanding(
    db: AsyncSession, user_id: str, loan_id: str, row: FinanceTransaction
) -> None:
    """Count one payment against its loan. The caller guarantees once per row: it runs
    only on the step that gives the row its loan as ``counter_account_id``."""
    loan = await finance_service.get_account(db, user_id, loan_id)
    if loan is None or loan.kind != "loan":
        return
    after = outstanding_after(
        loan.balance_minor, loan.balance_as_of, row.occurred_on, row.amount_minor
    )
    if after != loan.balance_minor:
        await finance_service.update_account(
            db,
            user_id,
            loan,
            {"balance_minor": after, "balance_as_of": loan.balance_as_of},  # not a new statement
            owner_edit=False,
        )


def _to_own_account(other: FinanceAccount, side: str) -> Flow:
    """Money between this account and another the owner tracks (tracker #3).

    Into one of their ``investment`` accounts it is invested, never moved (and back
    out of it, a redemption), as with an investment platform; the row still points at
    that account. Any other account kind: a transfer between their own accounts.
    """
    if other.kind != "investment":
        return Flow("own_account", "transfer", counter_account_id=other.id)
    platform = pipeline.account_label(other)
    if side == "debit":
        return Flow("investment", "investment", counterparty=platform, counter_account_id=other.id)
    return Flow(
        "redemption",
        "income",
        counterparty=platform,
        counter_account_id=other.id,
        tag=REDEMPTION_TAG,
    )


def classify(
    *,
    side: str | None,
    account: FinanceAccount | None,
    account_kind: str | None,
    payees: list[str | None],
    body: str,
    owner_name: str | None,
    owned: list[FinanceAccount],
    lender_names: dict[str, str] | None = None,
    amount_minor: int | None = None,
) -> Flow | None:
    """The first deterministic rule that fires for one leg, else ``None``.

    ``lender_names`` maps a loan account id to its newest report's ``lender_name``.
    """
    if side not in ("debit", "credit"):
        return None
    payee_text = " ".join(payee for payee in payees if payee)
    normalized = normalize_merchant(payee_text)
    others = [a for a in owned if account is None or a.id != account.id]
    kind = account.kind if account is not None else account_kind
    named = [a for a in others if names_last4(payee_text, a.last4)]
    debit_out = side == "debit" and kind in ("bank", "credit_card")
    if debit_out and (paid := _loan_payment(payee_text, body, others, lender_names, amount_minor)):
        return paid
    if len(named) == 1:
        return _to_own_account(named[0], side)
    if side == "debit" and kind in ("bank", "credit_card"):
        if (load := _wallet_load(payee_text, body, others)) is not None:
            return load
    elif side == "credit" and kind == "wallet" and fastag.says_load(body):
        return Flow("wallet_load", "transfer")  # the tag's side of a load
    matched, platform = investments.platform_for(payees)
    if side == "debit":
        if kind == "bank" and (bill := _card_bill(normalized, body, others)) is not None:
            return bill
        if matched:
            return Flow("investment", "investment", counterparty=platform)
    else:
        if kind == "credit_card" and says_payment_received(body):
            return Flow("card_payment", "transfer")
        if matched:
            return Flow("redemption", "income", counterparty=platform, tag=REDEMPTION_TAG)
    if any(is_own_name(payee, owner_name) for payee in payees):
        destination = [a for a in others if names_last4(body, a.last4)]
        if len(destination) == 1:
            return _to_own_account(destination[0], side)
        return Flow("self_name", "transfer", stage_reason=SELF_UNPAIRED)
    if side == "debit" and kind == "bank" and hygiene.says_cash_withdrawal(payee_text, body=body):
        # Cash out of an ATM is Spent the day it is withdrawn (#566): never asked, whatever
        # the model or a tag said. After every rule that proves the money is the owner's
        # own (a loan, a card bill, an own account); the owner's payee rule wins upstream.
        return Flow("cash_withdrawal", "expense")
    if side == "debit" and hygiene.says_moved(*payees):
        # "Transfer to payee Car", "Card payment to ...": money sent to someone we cannot
        # place, so it asks "spending or money moved?" instead of counting as spent.
        return Flow("moved_wording", "expense", stage_reason=verify.TYPE_UNCLEAR)
    return None


# --- Reasons and questions ----------------------------------------------------


def retyped(
    reasons: list[str] | tuple[str, ...],
    *,
    direction: str | None,
    credit_proven: bool,
    booking_type: str,
    own_reason: str | None,
) -> list[str]:
    """The open reasons once a rule decided the type (mirrors a payee rule):
    the model's type doubts go, the money-flow checks stay."""
    kept = [r for r in reasons if r not in _TYPE_REASONS and r not in OWN_REASONS]
    if direction is None:
        kept.append(verify.TYPE_UNCLEAR)
    elif verify.type_conflicts(direction, booking_type):
        kept.append(verify.TYPE_CONFLICT)
    unproven_inflow = booking_type in ("income", "refund") and not credit_proven
    if unproven_inflow and verify.TYPE_UNCLEAR not in kept:
        kept.append(verify.TYPE_UNCLEAR)
    ordered = ([own_reason] if own_reason else []) + kept
    if verify.NEW_ACCOUNT in ordered:  # asked first: one answer posts what waits on it
        ordered.remove(verify.NEW_ACCOUNT)
        ordered.insert(0, verify.NEW_ACCOUNT)
    return ordered


def question_for(
    reason: str,
    *,
    side: str | None,
    amount_minor: int,
    payee: str | None,
    booking_type: str,
    day,
    account: FinanceAccount | None,
    issuer: str | None = None,
) -> tuple[str | None, list[dict]]:
    amount = format_inr(amount_minor)
    if reason == SELF_UNPAIRED:
        if side == "credit":
            return (
                f"{amount} from {payee or 'you'} — moved from your own account?",
                [
                    {"label": "Yes, my account", "patch": {"direction": "transfer"}},
                    {"label": "No, money in", "patch": {"direction": "income"}},
                ],
            )
        return (
            f"{amount} to {payee or 'you'} — moved to your own account?",
            [
                {"label": "Yes, my account", "patch": {"direction": "transfer"}},
                {"label": "No, a payment", "patch": {"direction": "expense"}},
            ],
        )
    if reason == CARD_UNKNOWN:
        return (
            f"Paying your {issuer or 'credit'} card? {amount}",
            [
                {"label": "Yes, my card", "patch": {"direction": "transfer"}},
                {"label": "No, a payment", "patch": {"direction": "expense"}},
            ],
        )
    if reason == verify.NEW_ACCOUNT and account is not None:
        return (
            finance_service.account_review_question(account),
            finance_service.account_review_options(),
        )
    return pipeline.review_prompt(
        reason, amount_minor=amount_minor, payee=payee, direction=booking_type, day=day
    )


def family_question(amount_minor: int, payee: str | None, side: str | None) -> str:
    """The question a family-rule row asks while its type is still open."""
    amount = format_inr(amount_minor)
    who = payee or "family"
    if side == "debit":
        return f"{amount} to {who} — family, spending or money moved?"
    if side == "credit":
        return f"{amount} from {who} — family, came in or money moved?"
    return f"{amount} with {who} — family money sent or received?"


# --- Lookups ------------------------------------------------------------------


def _surname_from_email(first: str, email: str | None) -> str | None:
    """The part of the owner's own e-mail address beyond their first name
    ("ravi.tejaswi@…", "ravitejaswi92@…" -> "tejaswi"), when it starts or ends with it."""
    local = (email or "").split("@", 1)[0].lower()
    parts = [part for part in re.split(r"[^a-z]+", local) if part]
    if len(parts) > 1 and first in parts:
        others = [part for part in parts if part != first]
        return others[0] if len(others[0]) >= 3 else None
    if len(parts) != 1:
        return None
    joined = parts[0]
    if joined.startswith(first) and len(joined) - len(first) >= 3:
        return joined[len(first) :]
    if joined.endswith(first) and len(joined) - len(first) >= 3:
        return joined[: -len(first)]
    return None


async def _surname_from_confirmed_moves(db: AsyncSession, user_id: str, first: str) -> str | None:
    """A name the owner already confirmed as their own: a payee on a transfer they
    answered "yes, my account" to that is the first name plus one more name."""
    result = await db.execute(
        select(FinanceTransaction.counterparty, FinanceTransaction.merchant).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.user_edited.is_(True),
            FinanceTransaction.direction == "transfer",
        )
    )
    seen: dict[str, int] = {}
    for payees in result.all():
        for payee in payees:
            names = [
                t for t in _name_tokens(payee) if t not in _CHANNEL_WORDS and t not in _BANK_WORDS
            ]
            if len(names) == 2 and first in names:
                other = names[1 - names.index(first)]
                if len(other) >= 3:
                    seen[other] = seen.get(other, 0) + 1
    return max(seen, key=lambda name: seen[name]) if seen else None


async def _owner_name(db: AsyncSession, user_id: str) -> str | None:
    """The owner's name as far as the system can corroborate it.

    A profile name of one word ("Ravi") cannot tell "RAVI TEJASWI" from a stranger
    "Ravi Kumar", so the missing surname comes only from evidence that is the
    owner's own: their account e-mail address, else a payee name on a transfer
    they confirmed as their own. With neither, the single name stands alone.
    """
    user = await db.get(User, user_id)
    if user is None:
        return None
    tokens = _name_tokens(user.name)
    if len(tokens) != 1 or len(tokens[0]) < 3:
        return user.name
    surname = _surname_from_email(tokens[0], user.email) or await _surname_from_confirmed_moves(
        db, user_id, tokens[0]
    )
    return f"{user.name} {surname.title()}" if surname else user.name


async def _owned_accounts(db: AsyncSession, user_id: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(FinanceAccount.user_id == user_id, FinanceAccount.is_archived.is_(False))
        .order_by(FinanceAccount.created_at)
    )
    return list(result.scalars().all())


def _body(record: FinanceSourceRecord | None) -> str:
    if record is None or not record.raw_body_encrypted:
        return ""
    try:
        return decrypt_body(record.raw_body_encrypted)
    except Exception:  # noqa: BLE001 - unreadable evidence decides nothing
        return ""


@dataclass(frozen=True)
class Reading:
    """What verification proved about a stored email (from its extraction JSON)."""

    kind: str | None
    direction: str | None
    credit_proven: bool
    account_kind: str | None


def _reading(record: FinanceSourceRecord | None) -> Reading | None:
    if record is None or not record.extraction_encrypted:
        return None
    try:
        data = json.loads(decrypt_body(record.extraction_encrypted))
    except Exception:  # noqa: BLE001
        return None
    assessment = data.get("assessment") or {}
    return Reading(
        kind=assessment.get("kind"),
        direction=assessment.get("direction"),
        credit_proven=bool(assessment.get("credit_proven")),
        account_kind=assessment.get("account_kind"),
    )


async def _record_of(
    db: AsyncSession, user_id: str, row: FinanceTransaction
) -> FinanceSourceRecord | None:
    if not row.external_ref:
        return None
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == row.source,
            FinanceSourceRecord.external_message_id == row.external_ref,
        )
    )
    return result.scalar_one_or_none()


async def side_of(db: AsyncSession, user_id: str, row: FinanceTransaction) -> str | None:
    reading = _reading(await _record_of(db, user_id, row))
    return reading.direction if reading is not None else None


async def _staged_candidate(
    db: AsyncSession, user_id: str, transaction_id: str
) -> FinanceCaptureCandidate | None:
    result = await db.execute(
        select(FinanceCaptureCandidate)
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == transaction_id,
            FinanceCaptureCandidate.status == pipeline.STAGED,
        )
        .order_by(FinanceCaptureCandidate.created_at)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _credit_leg_accounts(
    db: AsyncSession, user_id: str, debit: FinanceTransaction
) -> set[str]:
    """Accounts whose evidence already sits on this debit as its other leg."""
    result = await db.execute(
        select(FinanceCaptureCandidate.account_id).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == debit.id,
            FinanceCaptureCandidate.account_id.is_not(None),
            FinanceCaptureCandidate.account_id != debit.account_id,
        )
    )
    return {account_id for account_id in result.scalars().all() if account_id}


def _may_pair(row: FinanceTransaction) -> bool:
    return (
        row.direction == "transfer"
        and row.account_id is not None
        and row.deleted_at is None
        and not row.user_edited
        and row.source != "manual"
    )


# --- Pairing ------------------------------------------------------------------


@dataclass(frozen=True)
class Paired:
    debit: FinanceTransaction
    reasons: tuple[str, ...]


async def _merge(
    db: AsyncSession, user_id: str, debit: FinanceTransaction, credit: FinanceTransaction
) -> tuple[str, ...]:
    """Fold the credit leg into the debit row: one row, both legs' evidence."""
    now = pipeline.utcnow()
    result = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == credit.id,
        )
    )
    for candidate in result.scalars().all():
        candidate.transaction_id = debit.id
        if candidate.status in (pipeline.STAGED, pipeline.AUTO_POSTED, pipeline.CHOSEN):
            candidate.status = pipeline.MERGED
            candidate.note = _PAIR_NOTE
            candidate.reviewed_at = now
    await finance_service.soft_delete_transaction(db, credit)

    update: dict = {}
    if debit.counter_account_id is None:
        update["counter_account_id"] = credit.account_id
    staged = await _staged_candidate(db, user_id, debit.id)
    open_reasons = list(staged.review_reasons or []) if staged is not None else []
    remaining = [reason for reason in open_reasons if reason not in ANSWERED_BY_PAIR]
    if debit.status == "needs_review":
        if not remaining:
            update["status"] = "posted"  # the other leg answered its only question
            if staged is not None:
                staged.status = pipeline.AUTO_POSTED
                staged.reviewed_at = now
        elif open_reasons and remaining[0] != open_reasons[0]:
            account = (
                await finance_service.get_account(db, user_id, debit.account_id)
                if debit.account_id
                else None
            )
            question, options = question_for(
                remaining[0],
                side="debit",
                amount_minor=debit.amount_minor,
                payee=debit.merchant or debit.counterparty,
                booking_type=debit.direction,
                day=debit.occurred_on,
                account=account,
            )
            if remaining[0] == pipeline.REASON_DUPLICATE:
                question = await pipeline.row_duplicate_question(db, user_id, question, debit)
            update["review_question"] = question
            update["review_options"] = options
        if staged is not None:
            staged.review_reasons = remaining
    if update:
        await finance_service.update_transaction(db, user_id, debit, update, owner_edit=False)
    write_effect(EffectResource.finance)
    await db.flush()
    return tuple(remaining)


async def pair(
    db: AsyncSession, user_id: str, row: FinanceTransaction, *, side: str | None
) -> Paired | None:
    """Merge ``row`` with the other leg of the same move, if it is in the ledger.

    The partner is a ``transfer`` of the same amount, on a different own account,
    within :data:`PAIR_DAYS`, from the other side (debit ↔ credit), neither
    owner-edited, with no counter account that points elsewhere, and both legs'
    open reasons in :data:`PAIRABLE`. The nearest day wins. A debit already
    paired takes a second credit only from the same account (a repeat alert).
    """
    if side not in ("debit", "credit") or not _may_pair(row):
        return None
    opposite = "credit" if side == "debit" else "debit"
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == row.source,
            FinanceTransaction.direction == "transfer",
            FinanceTransaction.amount_minor == row.amount_minor,
            FinanceTransaction.occurred_on >= row.occurred_on - timedelta(days=PAIR_DAYS),
            FinanceTransaction.occurred_on <= row.occurred_on + timedelta(days=PAIR_DAYS),
            FinanceTransaction.account_id.is_not(None),
            FinanceTransaction.account_id != row.account_id,
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.id != row.id,
        )
    )
    others = sorted(
        (other for other in result.scalars().all() if _may_pair(other)),
        key=lambda other: (abs((other.occurred_on - row.occurred_on).days), other.created_at),
    )
    fresh: list[tuple[FinanceTransaction, FinanceTransaction]] = []
    repeats: list[tuple[FinanceTransaction, FinanceTransaction]] = []
    for other in others:
        debit, credit = (row, other) if side == "debit" else (other, row)
        if debit.counter_account_id not in (None, credit.account_id):
            continue
        if credit.counter_account_id not in (None, debit.account_id):
            continue
        if await side_of(db, user_id, other) != opposite:
            continue
        legs = await _credit_leg_accounts(db, user_id, debit)
        if legs - {credit.account_id}:
            continue  # already the move to another account
        (repeats if legs else fresh).append((debit, credit))
    for debit, credit in fresh + repeats:
        if not (
            await investments.open_reasons(db, user_id, debit.id) <= PAIRABLE
            and await investments.open_reasons(db, user_id, credit.id) <= PAIRABLE
        ):
            continue
        return Paired(debit=debit, reasons=await _merge(db, user_id, debit, credit))
    return None


# --- Ask a repeat card payee once ---------------------------------------------


async def _without_repeat_card_question(
    db: AsyncSession, user_id: str, flow: Flow | None, payees: list[str | None]
) -> Flow | None:
    """ "Paying your Utkarsh card?" is asked once per payee.

    When the owner already answered it for the same payee text, that answer stands
    for its siblings: a posted transfer to that payee (they said "yes, my card")
    books the bill as a transfer without asking again; a payment they edited
    ("no") leaves it a payment.
    """
    if flow is None or flow.stage_reason != CARD_UNKNOWN:
        return flow
    names = [payee for payee in payees if payee]
    if not names:
        return flow
    result = await db.execute(
        select(
            FinanceTransaction.direction,
            FinanceTransaction.status,
            FinanceTransaction.user_edited,
        )
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.status == "posted",
            FinanceTransaction.direction.in_(("transfer", "expense")),
            or_(FinanceTransaction.counterparty.in_(names), FinanceTransaction.merchant.in_(names)),
        )
        .order_by(FinanceTransaction.updated_at.desc())
    )
    for direction, _status, edited in result.all():
        # "Yes, my card" leaves the row a posted transfer (no edit to record); "No, a
        # payment" turns it into an expense the owner edited.
        if direction == "transfer":
            return replace(flow, stage_reason=None)
        if edited:
            return None
    return flow


# --- The booking hook ---------------------------------------------------------


async def book(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    parsed: ParsedCandidate,
    *,
    assessment: verify.Assessment,
    account: FinanceAccount | None,
    rule,
) -> tuple[pipeline.IngestOutcome, tuple[str, ...]]:
    """Classify one verified leg, book it through the shared core, then pair it.

    A **family** payee rule wins like any rule (so a family member is never a
    self-transfer), and the leg is booked at its plain type first — the
    candidate and its duplicate matching keep the proven side — then the row
    becomes family with that side. A refund or an investment never does.
    """
    reasons = list(parsed.stage_reasons)
    family_flow: str | None = None
    if parsed.kind == FAMILY:
        if assessment.booking_type in ("refund", "investment"):
            parsed = replace(parsed, kind=assessment.booking_type)
        else:
            family_flow = "in" if assessment.direction == "credit" else "out"
            parsed = replace(parsed, kind="income" if family_flow == "in" else "expense")
    flow: Flow | None = None
    if not (rule is not None and rule.direction):  # the owner's payee rule wins
        flow = classify(
            side=assessment.direction,
            account=account,
            account_kind=assessment.account_kind,
            payees=[parsed.counterparty, parsed.merchant],
            body=_body(record),
            owner_name=await _owner_name(db, user_id),
            owned=(owned := await _owned_accounts(db, user_id)),
            lender_names=await _lender_names(db, user_id, owned),
            amount_minor=parsed.amount_minor,
        )
        flow = await _without_repeat_card_question(
            db, user_id, flow, [parsed.counterparty, parsed.merchant]
        )
    if flow is not None and parsed.amount_minor is not None:
        prior_first = reasons[0] if reasons else None
        reasons = retyped(
            reasons,
            direction=assessment.direction,
            credit_proven=assessment.credit_proven,
            booking_type=flow.booking_type,
            own_reason=flow.stage_reason,
        )
        question, options = parsed.review_question, tuple(parsed.review_options)
        if not reasons:
            question, options = None, ()
        elif reasons[0] != prior_first:
            asked, answers = question_for(
                reasons[0],
                side=assessment.direction,
                amount_minor=parsed.amount_minor,
                payee=parsed.merchant or parsed.counterparty,
                booking_type=flow.booking_type,
                day=parsed.occurred_on,
                account=account,
                issuer=flow.issuer,
            )
            question, options = asked, tuple(answers)
        tags = parsed.tags
        if flow.tag and flow.tag not in tags:
            tags = (*tags, flow.tag)
        parsed = replace(
            parsed,
            kind=flow.booking_type,
            counterparty=flow.counterparty or parsed.counterparty,
            tags=tags,
            stage_reason=reasons[0] if reasons else None,
            stage_reasons=tuple(reasons),
            review_question=question,
            review_options=options,
        )

    outcome = await pipeline.book_parsed(db, user_id, record, parsed)
    if outcome.status not in (pipeline.AUTO_POSTED, pipeline.STAGED) or not outcome.transaction_id:
        return outcome, tuple(reasons)
    row = await finance_service.get_transaction(db, user_id, outcome.transaction_id)
    if row is None:
        return outcome, tuple(reasons)
    if family_flow is not None:
        if not row.user_edited and row.direction in ("expense", "income"):
            update: dict = {"direction": FAMILY, "flow": family_flow}
            if row.status == "needs_review" and reasons and reasons[0] in _TYPE_REASONS:
                # The question was built for the plain type; a family row asks
                # its own, whose every answer keeps it family on a proven side
                # (or says which way it went when the alert never did).
                side = assessment.direction if assessment.direction in ("debit", "credit") else None
                update["review_question"] = family_question(
                    row.amount_minor, parsed.merchant or parsed.counterparty, side
                )
                update["review_options"] = finance_service.person_payee_review_options(
                    side, current=FAMILY
                )
            await finance_service.update_transaction(db, user_id, row, update, owner_edit=False)
        return outcome, tuple(reasons)
    if (
        flow is not None
        and flow.counter_account_id
        and row.counter_account_id is None
        and row.account_id != flow.counter_account_id
    ):
        await finance_service.update_transaction(
            db, user_id, row, {"counter_account_id": flow.counter_account_id}, owner_edit=False
        )
        if flow.rule == "loan_payment" and row.direction == "transfer":
            await _lower_outstanding(db, user_id, flow.counter_account_id, row)
    paired = await pair(db, user_id, row, side=assessment.direction)
    if paired is None:
        return outcome, tuple(reasons)
    if paired.debit.id != row.id:  # this email was the credit leg: it is evidence now
        return (
            pipeline.IngestOutcome(
                source_record_id=record.id,
                status=pipeline.MERGED,
                candidate_id=outcome.candidate_id,
                transaction_id=paired.debit.id,
                note=_PAIR_NOTE,
            ),
            (),
        )
    status = pipeline.AUTO_POSTED if paired.debit.status == "posted" else pipeline.STAGED
    return replace(outcome, status=status), paired.reasons


# --- One-time backfill over rows booked before #355 ---------------------------

_BACKFILL_DIRECTIONS = ("expense", "transfer", "income", "refund", "investment")


async def _apply_flow(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    record: FinanceSourceRecord,
    flow: Flow,
    reading: Reading,
    account: FinanceAccount | None,
) -> bool:
    own = await pipeline.candidate_for_source(db, user_id, record.id)
    open_reasons = (
        list(own.review_reasons or [])
        if own is not None and own.status == pipeline.STAGED and row.status == "needs_review"
        else []
    )
    reasons = retyped(
        open_reasons,
        direction=reading.direction,
        credit_proven=reading.credit_proven,
        booking_type=flow.booking_type,
        own_reason=flow.stage_reason,
    )
    update: dict = {}
    if row.direction != flow.booking_type:
        update["direction"] = flow.booking_type
    if flow.counterparty and row.counterparty != flow.counterparty:
        update["counterparty"] = flow.counterparty
    if flow.tag and flow.tag not in (row.tags or []):
        update["tags"] = [*(row.tags or []), flow.tag]
    if (
        flow.counter_account_id
        and row.counter_account_id is None
        and row.account_id != flow.counter_account_id
    ):
        update["counter_account_id"] = flow.counter_account_id
    if reasons:
        if row.status == "posted" or not open_reasons or reasons[0] != open_reasons[0]:
            question, options = question_for(
                reasons[0],
                side=reading.direction,
                amount_minor=row.amount_minor,
                payee=row.merchant or row.counterparty,
                booking_type=flow.booking_type,
                day=row.occurred_on,
                account=account,
                issuer=flow.issuer,
            )
            if reasons[0] == pipeline.REASON_DUPLICATE:
                question = await pipeline.row_duplicate_question(db, user_id, question, row)
            update.update(
                {"status": "needs_review", "review_question": question, "review_options": options}
            )
        if own is not None:
            own.status = pipeline.STAGED
            own.review_reasons = reasons
            own.transaction_id = row.id
    elif row.status == "needs_review" and open_reasons:
        update["status"] = "posted"  # the rule answered what it waited for
        if own is not None:
            own.status = pipeline.AUTO_POSTED
            own.review_reasons = []
            own.reviewed_at = pipeline.utcnow()
    if not update:
        return False
    sets_loan = flow.rule == "loan_payment" and "counter_account_id" in update
    await finance_service.update_transaction(db, user_id, row, update, owner_edit=False)
    if sets_loan and row.direction == "transfer":
        await _lower_outstanding(db, user_id, flow.counter_account_id, row)
    return True


async def reclassify_for_account(db: AsyncSession, user_id: str, account: FinanceAccount) -> int:
    """An own account now exists: re-read the owner's *waiting* rows that name it.

    A transfer "to account ending xx4522" captured before that account was known
    asked a question (or posted as spending); once the account is created or
    confirmed, the same rule that would classify it today applies now, and the
    other leg pairs as always. Only rows whose payee names this account's last-4
    are touched, only the owner's un-edited waiting Gmail rows.
    """
    if not account.last4 or account.is_archived:
        return 0
    return await reclassify_existing(db, user_id, waiting_for=account)


async def reclassify_existing(
    db: AsyncSession, user_id: str, *, waiting_for: FinanceAccount | None = None
) -> int:
    """Run the rules and the pairing over the owner's existing captured rows.

    Idempotent: a row already typed as a rule says is left alone, a merged leg
    is gone, and ``user_edited`` / manual rows are never read. With ``waiting_for``
    only waiting (``needs_review``) rows whose rule result points at that account
    are changed (:func:`reclassify_for_account`).
    """
    owner_name = await _owner_name(db, user_id)
    owned = await _owned_accounts(db, user_id)
    lender_names = await _lender_names(db, user_id, owned)
    by_id = {account.id: account for account in owned}
    statuses = ("needs_review",) if waiting_for is not None else ("posted", "needs_review")
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == "gmail",
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.status.in_(statuses),
            FinanceTransaction.direction.in_(_BACKFILL_DIRECTIONS),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    rows = list(result.scalars().all())
    sides: dict[str, str | None] = {}
    changed = 0
    touched: set[str] = set()
    for row in rows:
        record = await _record_of(db, user_id, row)
        reading = _reading(record)
        if record is None or reading is None or reading.kind == "investment_confirmation":
            continue
        sides[row.id] = reading.direction
        rule = await finance_service.find_payee_rule(db, user_id, row.counterparty)
        if rule is None:
            rule = await finance_service.find_payee_rule(db, user_id, row.merchant)
        if rule is not None and rule.direction:
            continue
        account = by_id.get(row.account_id) if row.account_id else None
        if (
            row.status == "posted"
            and row.review_question
            and (
                account is None
                or row.review_question != finance_service.account_review_question(account)
            )
        ):
            continue  # the owner answered its type question: their answer stands
        flow = classify(
            side=reading.direction,
            account=account,
            account_kind=reading.account_kind,
            payees=[row.counterparty, row.merchant],
            body=_body(record),
            owner_name=owner_name,
            owned=owned,
            lender_names=lender_names,
            amount_minor=row.amount_minor,
        )
        if flow is not None and flow.stage_reason and row.counter_account_id:
            flow = replace(flow, stage_reason=None)  # already paired: the destination is known
        flow = await _without_repeat_card_question(
            db, user_id, flow, [row.counterparty, row.merchant]
        )
        if waiting_for is not None and (flow is None or flow.counter_account_id != waiting_for.id):
            sides.pop(row.id, None)
            continue
        if flow is not None and await _apply_flow(db, user_id, row, record, flow, reading, account):
            changed += 1
            touched.add(row.id)
    for row in rows:
        if waiting_for is not None and row.id not in touched:
            continue
        paired = row.id in sides and _may_pair(row)
        if paired and await pair(db, user_id, row, side=sides[row.id]) is not None:
            changed += 1
    return changed


async def backfill_once(db: AsyncSession, user_id: str) -> None:
    """Classify and pair rows booked before #355, once per owner; never raises.

    The marker is a ``finance_import_cursors`` row (source ``flow-backfill``,
    watermark :data:`BACKFILL_VERSION`); a failure rolls back and retries on the
    next pass. Runs after a pass has committed its own writes.
    """
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == BACKFILL_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == BACKFILL_VERSION:
        return
    try:
        changed = await reclassify_existing(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=BACKFILL_SOURCE)
            db.add(marker)
        marker.watermark = BACKFILL_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance own-money backfill user=%s changed=%d", user_id, changed)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance own-money backfill failed user=%s", user_id)


async def loan_payments_existing(db: AsyncSession, user_id: str) -> int:
    """Move the owner's loan payments already booked as anything but a loan move.

    Unlike :func:`reclassify_existing` it also reads rows the owner *answered* as
    spending (their type question stands there), because the answer predates the
    loan account. Rows with ``user_edited`` (the owner typed them) are never read, nor
    rows a payee rule types. Each row is retyped and given its loan once, and only that
    step lowers the outstanding, so a re-read changes nothing.
    """
    owned = await _owned_accounts(db, user_id)
    lender_names = await _lender_names(db, user_id, owned)
    if not any(account.kind == "loan" for account in owned):
        return 0
    by_id = {account.id: account for account in owned}
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == "gmail",
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.status.in_(("posted", "needs_review")),
            FinanceTransaction.direction.in_(("expense", "transfer")),
            FinanceTransaction.counter_account_id.is_(None),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    changed = 0
    for row in result.scalars().all():
        record = await _record_of(db, user_id, row)
        reading = _reading(record)
        if record is None or reading is None or reading.direction != "debit":
            continue
        rule = await finance_service.find_payee_rule(db, user_id, row.counterparty)
        if rule is None:
            rule = await finance_service.find_payee_rule(db, user_id, row.merchant)
        if rule is not None and rule.direction:
            continue
        account = by_id.get(row.account_id) if row.account_id else None
        flow = classify(
            side="debit",
            account=account,
            account_kind=reading.account_kind,
            payees=[row.counterparty, row.merchant],
            body=_body(record),
            owner_name=None,
            owned=owned,
            lender_names=lender_names,
            amount_minor=row.amount_minor,
        )
        if flow is None or flow.rule != "loan_payment":
            continue
        if await _apply_flow(db, user_id, row, record, flow, reading, account):
            changed += 1
    return changed


async def loan_backfill_once(db: AsyncSession, user_id: str) -> None:
    """Move loan payments booked before the loan account existed, once per owner.

    Marker: a ``finance_import_cursors`` row (source :data:`LOAN_BACKFILL_SOURCE`,
    watermark :data:`LOAN_BACKFILL_VERSION`). With no loan account yet nothing is
    marked, so the pass waits for the account. Never raises; a failure rolls back and
    retries on the next pass.
    """
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == LOAN_BACKFILL_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == LOAN_BACKFILL_VERSION:
        return
    try:
        if not any(a.kind == "loan" for a in await _owned_accounts(db, user_id)):
            return
        changed = await loan_payments_existing(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=LOAN_BACKFILL_SOURCE)
            db.add(marker)
        marker.watermark = LOAN_BACKFILL_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance loan-payment backfill user=%s changed=%d", user_id, changed)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance loan-payment backfill failed user=%s", user_id)


# --- One-time questions over rows that look like own money or repeats --------

HYGIENE_SOURCE = "money-hygiene"
HYGIENE_VERSION = "money-hygiene-v1"


async def _hygiene_reason(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    record: FinanceSourceRecord,
    reading: Reading | None,
    candidate: FinanceCaptureCandidate,
    *,
    owner_name: str | None,
    owned: list[FinanceAccount],
    account: FinanceAccount | None,
) -> str | None:
    """Why this posted row should ask, or ``None``: a repeat of an older row (the
    newer of two asks, so one answer settles the pair), else money that may be moving
    between the owner's own accounts."""
    match = await pipeline._find_related_repeat(  # noqa: SLF001 - the capture matcher
        db,
        user_id,
        candidate,
        exclude_transaction_id=row.id,
        direction=row.direction,
        flow=row.flow,
    )
    if match.kind == "medium" and match.transaction_id:
        other = await finance_service.get_transaction(db, user_id, match.transaction_id)
        if other is not None and (other.created_at, other.id) < (row.created_at, row.id):
            return pipeline.REASON_DUPLICATE
    if row.direction != "expense":
        return None
    if hygiene.says_cash_withdrawal(row.counterparty, row.merchant, row.title, body=_body(record)):
        return None  # cash is Spent (#566)
    if hygiene.has_own_money_tag(row.tags) or hygiene.says_moved(row.counterparty, row.merchant):
        return verify.TYPE_UNCLEAR
    if reading is not None:
        flow = classify(
            side=reading.direction,
            account=account,
            account_kind=reading.account_kind,
            payees=[row.counterparty, row.merchant],
            body=_body(record),
            owner_name=owner_name,
            owned=owned,
            amount_minor=row.amount_minor,
        )
        if flow is not None and flow.booking_type == "transfer":
            return verify.TYPE_UNCLEAR
    return None


async def raise_hygiene_questions(db: AsyncSession, user_id: str) -> int:
    """Ask about posted rows that look like own money or a repeated charge.

    Rows booked before these rules counted own-money movement and repeats as
    spending. They are **never rewritten**: each becomes a Money question (the
    deterministic "spending or money moved?" or the existing "a separate payment?"),
    which the bell mirrors under its cap. Owner-edited rows, rows the owner already
    answered, and rows already asking are skipped, so re-running changes nothing.
    """
    owner_name = await _owner_name(db, user_id)
    owned = await _owned_accounts(db, user_id)
    by_id = {account.id: account for account in owned}
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == "gmail",
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.status == "posted",
            FinanceTransaction.direction.in_(("expense", "transfer")),
        )
        .order_by(FinanceTransaction.created_at, FinanceTransaction.id)
    )
    raised = 0
    for row in list(result.scalars().all()):
        account = by_id.get(row.account_id) if row.account_id else None
        if row.review_question and (
            account is None
            or row.review_question != finance_service.account_review_question(account)
        ):
            continue  # already asked, or answered: the owner's answer stands
        record = await _record_of(db, user_id, row)
        if record is None:
            continue
        candidate = await pipeline.candidate_for_source(db, user_id, record.id)
        if candidate is None:
            continue
        reason = await _hygiene_reason(
            db,
            user_id,
            row,
            record,
            _reading(record),
            candidate,
            owner_name=owner_name,
            owned=owned,
            account=account,
        )
        if reason == verify.TYPE_UNCLEAR:
            rule = await finance_service.find_payee_rule(db, user_id, row.counterparty)
            if rule is None:
                rule = await finance_service.find_payee_rule(db, user_id, row.merchant)
            if rule is not None and rule.direction:
                continue  # the owner's payee rule decided its type
        if reason is None:
            continue
        question, options = question_for(
            reason,
            side=None,
            amount_minor=row.amount_minor,
            payee=row.merchant or row.counterparty,
            booking_type=row.direction,
            day=row.occurred_on,
            account=account,
        )
        if reason == pipeline.REASON_DUPLICATE:
            repeat = await pipeline._find_related_repeat(  # noqa: SLF001 - the capture matcher
                db,
                user_id,
                candidate,
                exclude_transaction_id=row.id,
                direction=row.direction,
                flow=row.flow,
            )
            question = await pipeline.row_duplicate_question(
                db, user_id, question, row, earlier=repeat.transaction_id
            )
        candidate.status = pipeline.STAGED
        candidate.review_reasons = [reason]
        candidate.transaction_id = row.id
        await finance_service.update_transaction(
            db,
            user_id,
            row,
            {"status": "needs_review", "review_question": question, "review_options": options},
            owner_edit=False,
        )
        raised += 1
    return raised


async def hygiene_once(db: AsyncSession, user_id: str) -> None:
    """:func:`raise_hygiene_questions` once per owner (marker: a
    ``finance_import_cursors`` row, source ``money-hygiene``); never raises."""
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == HYGIENE_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == HYGIENE_VERSION:
        return
    try:
        raised = await raise_hygiene_questions(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=HYGIENE_SOURCE)
            db.add(marker)
        marker.watermark = HYGIENE_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance money-hygiene questions user=%s raised=%d", user_id, raised)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance money-hygiene backfill failed user=%s", user_id)


# --- One-time cashback flag over refunds booked before #527 -------------------

CASHBACK_SOURCE = "cashback-backfill"
CASHBACK_VERSION = "cashback-v1"


async def flag_existing_cashback(db: AsyncSession, user_id: str) -> int:
    """Flag captured card refunds whose stored email proves cashback.

    Only ``cashback`` is set: not the Head, the status or any review field. An
    owner-edited, deleted or non-Gmail row is never read. Idempotent.
    """
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == "gmail",
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.direction == "refund",
            FinanceTransaction.cashback.is_(False),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    flagged = 0
    for row in result.scalars().all():
        record = await _record_of(db, user_id, row)
        reading = _reading(record)
        if (
            reading is None
            or reading.direction != "credit"
            or not (reading.account_kind == "credit_card" or reading.kind == "card_alert")
            or not cashback.says_cashback(_body(record))
        ):
            continue
        row.cashback = True
        flagged += 1
    if flagged:
        await db.flush()
    return flagged


async def cashback_once(db: AsyncSession, user_id: str) -> None:
    """:func:`flag_existing_cashback` once per owner (marker: a
    ``finance_import_cursors`` row, source ``cashback-backfill``); never raises."""
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == CASHBACK_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == CASHBACK_VERSION:
        return
    try:
        flagged = await flag_existing_cashback(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=CASHBACK_SOURCE)
            db.add(marker)
        marker.watermark = CASHBACK_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance cashback backfill user=%s flagged=%d", user_id, flagged)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance cashback backfill failed user=%s", user_id)
