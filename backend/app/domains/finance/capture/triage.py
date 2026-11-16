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
4. ``promo_sender`` — a marketing sender (``mailers.``, ``promomail.``,
   ``offers.``, ``marketing.``, ``news.``, ``digest.``, ``updates.`` …) whose body
   has no transaction verb pointing at a money figure.
5. ``no_amount`` — the body states no money figure at all.

Anything else goes to the model, with the body shrunk first
(``extraction.prepare_body``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parseaddr

from app.domains.finance.capture import amounts
from app.domains.finance.capture.extraction import prepare_body
from app.domains.finance.capture.trust import sender_class
from app.domains.finance.capture.verify import OTP_LANGUAGE, body_guard

UNTRUSTED_SENDER = "untrusted_sender"
OTP = "otp"
STATEMENT = "statement"
PROMO_SENDER = "promo_sender"
NO_AMOUNT = "no_amount"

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
_CAS_RE = re.compile(r"consolidated account statement|\bCAS\b|statement", re.IGNORECASE)


@dataclass(frozen=True)
class Triage:
    reason: str
    kind: str
    parse_state: str = "ignored"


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
    *, sender: str | None, subject: str | None, dkim_domain: str | None, body: str
) -> Triage | None:
    """The settled outcome for this email, or ``None`` to ask the model."""
    klass = sender_class(dkim_domain)
    if klass is None:
        return Triage(UNTRUSTED_SENDER, "other")
    text = prepare_body(body, klass)
    if body_guard(text) == OTP_LANGUAGE:
        return Triage(OTP, "otp")
    dkim = (dkim_domain or "").lower()
    if _matches(dkim, CAS_SENDERS) and _CAS_RE.search(f"{subject or ''} {text}"):
        return Triage(STATEMENT, "statement")
    if klass == "bank" and _STATEMENT_NOTICE_RE.search(f"{subject or ''} {text}"):
        return Triage(STATEMENT, "statement")
    anchoring = amounts.anchor(text)
    if _promo_sender(_domain(sender), dkim) and not anchoring.transaction:
        return Triage(PROMO_SENDER, "promo")
    if not amounts.money_figures(text):
        return Triage(NO_AMOUNT, "other")
    return None
