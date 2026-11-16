"""Receipt enrichment: a verified merchant receipt improves the bank debit it paid (#356).

A merchant receipt (Swiggy, Zepto, Agoda, Uber, Amazon …) never books anything.
It is kept as evidence by the extraction pass; this module lets it *enrich* the
matching bank or card debit with a better title, Head, tags, place and the
receipt itself as evidence.

* **Usable** — the sender's DKIM domain is on the merchant allowlist, and the
  order total is proven verbatim in the body by the same verification the
  processor ran (:func:`verify.assess`, never relaxed here). The receipt facts
  (merchant, total in paise, order date, items summary, place) are read from the
  record's encrypted extraction; there is no separate store.
* **Matching** — an owner expense with the receipt's exact total, an order date
  within ``-1/+2`` days of the debit's day and a similar merchant (the payee key
  of the receipt's merchant against the row's merchant, counterparty and title,
  or a known aggregator descriptor such as ``RAZ*SWIGGY`` / ``BLINK COMMERCE``).
  One candidate enriches; several pick the closest day; a tie waits.
* **Enrichment** — only a row the owner has not edited, written with
  ``owner_edit=False``. Amount, My share, direction and status never change.
  The receipt joins the row's evidence as a ``merged`` capture candidate (no
  candidate means the receipt is still waiting).
* **Waiting** — a receipt with no debit waits; a debit that books later (either
  order) tries the waiting receipts. A receipt that has waited more than
  :data:`WAIT_DAYS` since it was captured stays evidence only.

:func:`after_write` is the one hook the processor calls after each write.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, timedelta

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import user_tz
from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline, verify
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.extraction import (
    PROMPT_VERSION,
    EmailExtraction,
)
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.capture.trust import institution_for_domain, sender_class
from app.domains.finance.models import FinanceTransaction
from app.domains.finance.normalize import normalize_place, normalize_tags, payee_match_key

logger = logging.getLogger(__name__)

# A receipt waits this long (from capture) for its debit.
WAIT_DAYS = 7
# The debit lands this many days before / after the order date.
DAYS_BEFORE = 1
DAYS_AFTER = 2
# An extracted order date further from the received day than this is not believed.
ORDER_DATE_BEFORE = timedelta(days=45)
ORDER_DATE_AFTER = timedelta(days=1)

RECEIPT_KIND = "merchant_receipt"
RECEIPT_NOTE = "Merchant receipt matched this payment."
# What the processor writes on a receipt it kept (a prefix test), and what a
# backfill leaves on one that found no payment inside the waiting window.
KEPT_NOTE_PREFIX = "Receipt kept to enrich"
UNMATCHED_NOTE = "Receipt kept as evidence; no matching payment."

# Statement descriptors a bank or card prints for a merchant, by the merchant's
# display name (lowercase). Matched on whole words of the row's text.
_DESCRIPTORS: dict[str, tuple[str, ...]] = {
    "swiggy": ("swiggy", "bundl technologies"),
    "zomato": ("zomato",),
    "zepto": ("zepto", "kiranakart"),
    "blinkit": ("blinkit", "blink commerce", "grofers"),
    "bigbasket": ("bigbasket", "innovative retail"),
    "amazon": ("amazon", "amzn"),
    "amazon pay": ("amazon", "amzn"),
    "prime video": ("amazon", "prime video"),
    "flipkart": ("flipkart",),
    "myntra": ("myntra",),
    "uber": ("uber",),
    "ola": ("ola", "ani technologies"),
    "rapido": ("rapido", "roppen"),
    "agoda": ("agoda",),
    "booking.com": ("booking com", "booking"),
    "makemytrip": ("makemytrip", "make my trip", "mmt"),
    "goibibo": ("goibibo",),
    "irctc": ("irctc",),
    "indigo": ("indigo", "interglobe"),
    "air india": ("air india",),
    "bookmyshow": ("bookmyshow", "bigtree"),
    "apple": ("apple",),
    "google": ("google",),
    "netflix": ("netflix",),
    "spotify": ("spotify",),
    "airtel": ("airtel",),
    "jio": ("jio", "reliance jio"),
    "nykaa": ("nykaa",),
    "cred": ("cred",),
}

_NON_WORD = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Receipt:
    """A verified receipt's facts (all proven or drawn from a proven email)."""

    record_id: str
    merchant: str  # the allowlisted display name ("Swiggy")
    seller: str | None  # what the model read ("Paradise Biryani")
    total_minor: int
    order_date: date
    items_summary: str | None
    place: str | None
    head: str | None
    tags: tuple[str, ...]


# --- Reading a usable receipt ---------------------------------------------------


async def _received_day(db: AsyncSession, user_id: str, record: FinanceSourceRecord) -> date:
    moment = record.received_at or pipeline.utcnow()
    tz = await user_tz(db, user_id)
    return moment.replace(tzinfo=UTC).astimezone(tz).date()


async def load_receipt(
    db: AsyncSession, user_id: str, record: FinanceSourceRecord
) -> Receipt | None:
    """The record's receipt facts, or ``None`` unless it is a usable receipt.

    Usable: a merchant-allowlisted DKIM domain and an order total the body states
    verbatim, re-proven here from the stored email by the processor's own
    verification.
    """
    if (
        record.kind != RECEIPT_KIND
        or not record.extraction_encrypted
        or not record.raw_body_encrypted
    ):
        return None
    if sender_class(record.dkim_domain) != "merchant":
        return None
    try:
        stored = json.loads(decrypt_body(record.extraction_encrypted))
        extraction = EmailExtraction.model_validate(stored["extraction"])
        body = decrypt_body(record.raw_body_encrypted)
    except Exception:  # noqa: BLE001 - unreadable evidence is simply not usable
        return None
    assessment = verify.assess(
        extraction, body=body, dkim_domain=record.dkim_domain, received_at=record.received_at
    )
    if (
        assessment.action != verify.RECEIPT
        or not assessment.amount_verified
        or not assessment.amount_minor
        or assessment.amount_minor <= 0
        or extraction.receipt is None
    ):
        return None
    merchant = institution_for_domain(record.dkim_domain)
    if not merchant:
        return None
    received = await _received_day(db, user_id, record)
    order_date = extraction.receipt.order_date
    if order_date is None or not (
        received - ORDER_DATE_BEFORE <= order_date <= received + ORDER_DATE_AFTER
    ):
        order_date = received
    items = (extraction.receipt.items_summary or "").strip()[:120] or None
    return Receipt(
        record_id=record.id,
        merchant=merchant,
        seller=extraction.receipt.merchant,
        total_minor=assessment.amount_minor,
        order_date=order_date,
        items_summary=items,
        place=extraction.receipt.place or extraction.place,
        head=extraction.head,
        tags=tuple(extraction.tags or ()),
    )


# --- Matching ---------------------------------------------------------------------


def _words(text: str | None) -> str:
    return f" {_NON_WORD.sub(' ', (text or '').lower()).strip()} "


def _merchant_similar(receipt: Receipt, row: FinanceTransaction) -> bool:
    """The receipt's merchant against the row's merchant, counterparty and title."""
    texts = [row.merchant, row.counterparty, row.title]
    haystack = " ".join(_words(text) for text in texts if text)
    for descriptor in _DESCRIPTORS.get(receipt.merchant.lower(), ()):
        if f" {descriptor} " in haystack:
            return True
    wanted = payee_match_key(receipt.merchant)
    wanted_tokens = set(wanted.split()) if wanted else set()
    for text in texts:
        key = payee_match_key(text)
        if not key or not wanted_tokens:
            continue
        tokens = set(key.split())
        if wanted_tokens <= tokens or tokens <= wanted_tokens:
            return True
    return False


def _already_receipted():
    """A row that already carries a receipt in its evidence."""
    return exists().where(
        FinanceCaptureCandidate.transaction_id == FinanceTransaction.id,
        FinanceCaptureCandidate.source_record_id == FinanceSourceRecord.id,
        FinanceSourceRecord.kind == RECEIPT_KIND,
    )


async def _choose_row(
    db: AsyncSession, user_id: str, receipt: Receipt
) -> FinanceTransaction | None:
    """The one debit this receipt belongs to, or ``None`` (none, or a tie)."""
    rows = (
        (
            await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.deleted_at.is_(None),
                    FinanceTransaction.source == "gmail",
                    FinanceTransaction.direction == "expense",
                    FinanceTransaction.status.in_(("posted", "needs_review")),
                    FinanceTransaction.amount_minor == receipt.total_minor,
                    FinanceTransaction.occurred_on
                    >= receipt.order_date - timedelta(days=DAYS_BEFORE),
                    FinanceTransaction.occurred_on
                    <= receipt.order_date + timedelta(days=DAYS_AFTER),
                    ~_already_receipted(),
                )
            )
        )
        .scalars()
        .all()
    )
    similar = [row for row in rows if _merchant_similar(receipt, row)]
    if not similar:
        return None
    if len(similar) == 1:
        return similar[0]
    gap = {row.id: abs((row.occurred_on - receipt.order_date).days) for row in similar}
    best = min(gap.values())
    closest = [row for row in similar if gap[row.id] == best]
    return closest[0] if len(closest) == 1 else None


# --- Enrichment -------------------------------------------------------------------


def _title(receipt: Receipt) -> str:
    if receipt.items_summary:
        return f"{receipt.merchant}: {receipt.items_summary}"[:200]
    return receipt.merchant[:200]


async def _head_id(db: AsyncSession, user_id: str, name: str | None) -> str | None:
    """The owner's Head of that name — never created."""
    if not name:
        return None
    heads = await finance_service.list_heads(db, user_id, seed=False)
    for head in heads:
        if head.name.lower() == name.strip().lower():
            return head.id
    return None


async def _enrich(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    receipt: Receipt,
    row: FinanceTransaction,
) -> bool:
    """Apply one receipt to one row; ``False`` when the row is the owner's own."""
    if row.user_edited:
        return False
    data: dict = {"title": _title(receipt)}
    if row.head_id is None:
        head_id = await _head_id(db, user_id, receipt.head)
        if head_id is not None:
            data["head_id"] = head_id
    if not row.tags:
        tags = normalize_tags(receipt.tags)
        if tags:
            data["tags"] = tags
    if not row.place:
        place = normalize_place(receipt.place)
        if place:
            data["place"] = place
    await finance_service.update_transaction(db, user_id, row, data, owner_edit=False)
    db.add(
        FinanceCaptureCandidate(
            user_id=user_id,
            source=record.source,
            source_record_id=record.id,
            status=pipeline.MERGED,
            kind="unknown",
            trusted=True,
            amount_minor=receipt.total_minor,
            merchant=receipt.merchant,
            occurred_on=receipt.order_date,
            parser_version=PROMPT_VERSION,
            transaction_id=row.id,
            note=RECEIPT_NOTE,
            reviewed_at=pipeline.utcnow(),
        )
    )
    detail = receipt.items_summary
    record.summary = f"{receipt.merchant} receipt" + (f" · {detail}" if detail else "")
    record.summary = record.summary[:255]
    await db.flush()
    write_effect(EffectResource.finance)
    return True


# --- The hook ---------------------------------------------------------------------


async def _waiting_receipts(db: AsyncSession, user_id: str) -> list[FinanceSourceRecord]:
    """Receipt records with no candidate yet, captured within the waiting window."""
    cutoff = pipeline.utcnow() - timedelta(days=WAIT_DAYS)
    statement = select(FinanceSourceRecord).where(
        FinanceSourceRecord.user_id == user_id,
        FinanceSourceRecord.kind == RECEIPT_KIND,
        FinanceSourceRecord.parse_state == "extracted",
        FinanceSourceRecord.created_at >= cutoff,
        ~exists().where(FinanceCaptureCandidate.source_record_id == FinanceSourceRecord.id),
    )
    rows = await db.execute(statement.order_by(FinanceSourceRecord.received_at))
    return list(rows.scalars().all())


async def match_receipt(db: AsyncSession, user_id: str, record: FinanceSourceRecord) -> bool:
    """Try one waiting receipt against the owner's debits (once: a matched one is done)."""
    if await pipeline.candidate_for_source(db, user_id, record.id) is not None:
        return False
    receipt = await load_receipt(db, user_id, record)
    if receipt is None:
        return False
    row = await _choose_row(db, user_id, receipt)
    if row is None:
        return False
    return await _enrich(db, user_id, record, receipt, row)


async def match_debit(db: AsyncSession, user_id: str, transaction_id: str) -> bool:
    """A debit just booked: let a waiting receipt claim it (the receipt picks its row)."""
    row = await finance_service.get_transaction(db, user_id, transaction_id)
    if row is None or row.direction != "expense" or row.source != "gmail":
        return False
    for record in await _waiting_receipts(db, user_id):
        receipt = await load_receipt(db, user_id, record)
        if receipt is None or receipt.total_minor != row.amount_minor:
            continue
        chosen = await _choose_row(db, user_id, receipt)
        if chosen is not None and chosen.id == row.id:
            return await _enrich(db, user_id, record, receipt, row)
    return False


async def backfill(db: AsyncSession, user_id: str) -> int:
    """Match receipts stored before this shipped (and any still waiting); idempotent.

    Tries every unmatched receipt the processor kept that has not been given up
    on: those still inside the waiting window, and those never tried (older ones
    are tried once, then marked evidence-only so later passes skip them). Never
    touches an owner-edited row. Returns how many receipts enriched a debit.
    """
    cutoff = pipeline.utcnow() - timedelta(days=WAIT_DAYS)
    records = (
        (
            await db.execute(
                select(FinanceSourceRecord)
                .where(
                    FinanceSourceRecord.user_id == user_id,
                    FinanceSourceRecord.kind == RECEIPT_KIND,
                    FinanceSourceRecord.parse_state == "extracted",
                    ~exists().where(
                        FinanceCaptureCandidate.source_record_id == FinanceSourceRecord.id
                    ),
                    or_(
                        FinanceSourceRecord.created_at >= cutoff,
                        FinanceSourceRecord.parse_note.like(f"{KEPT_NOTE_PREFIX}%"),
                    ),
                )
                .order_by(FinanceSourceRecord.received_at)
            )
        )
        .scalars()
        .all()
    )
    matched = 0
    try:
        async with db.begin_nested():
            for record in records:
                if await match_receipt(db, user_id, record):
                    matched += 1
                elif record.created_at < cutoff:
                    record.parse_note = UNMATCHED_NOTE
            await db.flush()
    except Exception:  # noqa: BLE001
        logger.exception("receipt backfill failed user=%s", user_id)
        return 0
    return matched


async def after_write(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    *,
    transaction_id: str | None,
) -> None:
    """Receipt enrichment hook, called after each processor write; never raises.

    A receipt tries the owner's debits; a newly booked (or staged) debit tries
    the waiting receipts. Runs in a savepoint so a failure costs only the
    enrichment, never the booking that triggered it.
    """
    try:
        async with db.begin_nested():
            if record.kind == RECEIPT_KIND:
                await match_receipt(db, user_id, record)
            elif transaction_id:
                await match_debit(db, user_id, transaction_id)
    except Exception:  # noqa: BLE001
        logger.exception("receipt enrichment failed user=%s record=%s", user_id, record.id)
