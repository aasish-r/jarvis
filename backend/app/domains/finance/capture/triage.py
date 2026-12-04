"""Deterministic pre-triage: decide without a model call when code already knows (#354).

Every model call costs money, and most of a finance mailbox can never book. Pure
rules run first, in order; the first that fires settles the email with no call:

1. ``untrusted_sender`` — the DKIM domain is on no allowlist we use (bank,
   investment platform / CAS registrar, merchant for receipts). Such mail can
   never book or enrich, so it is ``ignored`` as ``other``.
2. ``otp`` — the body talks about an OTP (``verify.body_guard``; "never share
   your OTP" footers excluded): ``ignored`` as ``otp``.
3. ``statement`` — a CAS registrar's statement mail, or a bank's "statement is
   ready / total amount due / minimum amount due" notice: ``kind = statement``
   (CAS mail still reaches the statement hook, #359).
   A bank or trusted lender (``trust.loan_signer``) mailing a PDF whose subject or
   filename reads as a loan report (``_LOAN_RE``), and that is not a card
   statement from a bank on ``BANK_DKIM_DOMAINS`` (#543: any bank, not only HDFC or
   ICICI), is ``kind = statement`` too (reason ``loan_report``, #541), so it
   reaches the same statement hook.
4. ``promo_sender`` — a marketing sender (``mailers.``, ``promomail.``,
   ``offers.``, ``marketing.``, ``news.``, ``digest.``, ``updates.`` …) whose body
   has no transaction verb pointing at a money figure.
5. ``no_amount`` — the body states no money figure at all.

Before the statement rule, a bank's own balance notice ("The available balance in
your account ending XX9556 is Rs. INR 1,06,621.62 as of 03-DEC-26") with no
transaction verb is ``kind = balance_notice`` (reason ``balance_notice``): it books
nothing, and ``processor.apply_triage`` moves the account's balance
(``balance_notice``).

Anything else goes to the model, with the body shrunk first
(``extraction.prepare_body``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parseaddr

from app.domains.finance.capture import amounts
from app.domains.finance.capture.extraction import prepare_body
from app.domains.finance.capture.trust import loan_signer, sender_class
from app.domains.finance.capture.verify import OTP_LANGUAGE, body_guard

UNTRUSTED_SENDER = "untrusted_sender"
OTP = "otp"
STATEMENT = "statement"
PROMO_SENDER = "promo_sender"
NO_AMOUNT = "no_amount"
LOAN_REPORT = "loan_report"
BALANCE_NOTICE = "balance_notice"

TRIAGE_VERSION = "triage-v1"

PROMO_LABELS = frozenset(
    {
        "mailers",
        "mailer",
        "promomail",
        "promo",
        "promotions",
        "offers",
        "offer",
        "marketing",
        "news",
        "newsletter",
        "digest",
        "updates",
        "infoemails",
    }
)
PROMO_DOMAINS = ("smartbuyoffers.co",)
CAS_SENDERS = (
    "nsdl.co.in",
    "nsdl.com",
    "cdslindia.com",
    "cdslstatement.com",
    "camsonline.com",
    "kfintech.com",
    "mfcentral.com",
)
_STATEMENT_NOTICE_RE = re.compile(
    r"statement is (?:ready|now available|generated)|e-?statement|total amount due"
    r"|minimum amount due",
    re.IGNORECASE,
)
# CAS-specific wording only: CAMS/KFintech also send per-transaction
# confirmations that say "statement" and must reach the model.
_CAS_RE = re.compile(r"consolidated account statement|\bCAS\b", re.IGNORECASE)
# A lender's report by its subject or PDF name (#541): a valuation report, a loan or
# EMI statement, a credit line. The model decides whether it really is one.
_LOAN_RE = re.compile(
    r"\bloan\b|\bLAS\b|valuation report|drawing power|\bEMI\b|repayment|credit line|overdraft",
    re.IGNORECASE,
)

_FILENAME_SPLIT_RE = re.compile(r"[_\-.]|(?<=[a-z])(?=[A-Z])")


def looks_like_loan_report(
    dkim_domain: str | None, subject: str | None, pdf_names: tuple[str, ...]
) -> bool:
    """A bank or trusted lender mailed a PDF named like a loan report, not a card statement."""
    if loan_signer(dkim_domain) is None:
        return False
    # A filename's words are split by "_", "-", "." or camel case ("HomeLoan_SOA.pdf").
    names = tuple(_FILENAME_SPLIT_RE.sub(" ", name or "") for name in pdf_names)
    if not any(_LOAN_RE.search(text or "") for text in (subject, *names)):
        return False
    # Lazy: card_statements reaches the Gmail client; triage stays import-light.
    from app.domains.finance.capture import card_statements

    # Any bank's card statement (#543) goes to the card reader, not the loan reader.
    return not (
        card_statements.bank_signer(dkim_domain) is not None
        and card_statements.looks_like_card_statement("statement", subject, pdf_names)
    )


@dataclass(frozen=True)
class Triage:
    reason: str
    kind: str
    parse_state: str = "ignored"
    # The balance a bank's balance notice states (``balance_notice.BalanceNotice``).
    balance: object | None = None


def _domain(address: str | None) -> str:
    return parseaddr(address or "")[1].rpartition("@")[2].lower().strip(".")


def _matches(domain: str, suffixes: tuple[str, ...]) -> bool:
    return any(domain == s or domain.endswith("." + s) for s in suffixes)


def _promo_sender(*domains: str) -> bool:
    for domain in domains:
        if not domain:
            continue
        if _matches(domain, PROMO_DOMAINS):
            return True
        labels = domain.split(".")
        if len(labels) > 2 and labels[0] in PROMO_LABELS:
            return True
    return False


def triage(
    *,
    sender: str | None,
    subject: str | None,
    dkim_domain: str | None,
    body: str,
    has_pdf: bool = False,
    pdf_names: tuple[str, ...] = (),
) -> Triage | None:
    """The settled outcome for this email, or ``None`` to ask the model.

    Only cues that cannot hide a genuine alert settle it: the OTP guard reads
    the raw body (and ignores safety footers); a bank statement notice is
    decided by the subject, or by a body with no transaction verb in it; a bank
    sender's marketing subdomain still reaches the model when the body states
    money.
    """
    klass = sender_class(dkim_domain)
    if klass is None:
        return Triage(UNTRUSTED_SENDER, "other")
    if body_guard(body) == OTP_LANGUAGE:
        return Triage(OTP, "otp")
    text = prepare_body(body, klass)
    anchoring = amounts.anchor(text)
    rupees = [figure for figure in amounts.money_figures(text) if not figure.foreign]
    dkim = (dkim_domain or "").lower()
    if _matches(dkim, CAS_SENDERS) and (has_pdf or _CAS_RE.search(f"{subject or ''} {text}")):
        return Triage(STATEMENT, "statement")
    if has_pdf and looks_like_loan_report(dkim_domain, subject, pdf_names):
        return Triage(LOAN_REPORT, "statement")
    if klass == "bank" and not anchoring.verbs:
        # Lazy: balance_notice reaches the accounts service; triage stays import-light.
        from app.domains.finance.capture import balance_notice

        notice = balance_notice.read(text)
        if notice is not None:
            return Triage(BALANCE_NOTICE, balance_notice.KIND, balance=notice)
    if klass == "bank" and (
        _STATEMENT_NOTICE_RE.search(subject or "")
        or (_STATEMENT_NOTICE_RE.search(text) and not anchoring.verbs)
    ):
        return Triage(STATEMENT, "statement")
    promo = _promo_sender(_domain(sender), dkim) and not anchoring.verbs
    if promo and not (klass == "bank" and rupees):
        return Triage(PROMO_SENDER, "promo")
    if not rupees:
        return Triage(NO_AMOUNT, "other")
    return None
