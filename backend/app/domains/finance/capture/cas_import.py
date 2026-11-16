"""CAS emails → holdings: fetch, decrypt, parse, replace (#359).

The pass runs right after the email-extraction pass (``processor.run_after_sync``)
and again whenever the owner saves a CAS password:

1. **Discover.** Gmail evidence that the model read as a statement (or whose
   subject names a CAS), signed by a DKIM domain on ``cas.CAS_DKIM_DOMAINS`` and
   carrying a PDF attachment, gets one ``finance_cas_statements`` row
   (``pending``). One row per evidence record: the import is idempotent.
2. **Read, then commit.** Pending rows, the Gmail credential and the stored
   password are read and the transaction committed *before* any network call.
3. **Fetch** the PDF bytes (``gmail_client.fetch_attachment``, in a thread),
   **decrypt and extract** text in memory (``cas_pdf``, in a thread) and
   **parse** deterministically (``cas_parser``). The bytes are never stored.
4. **Write** one statement's outcome and commit: ``needs_password`` /
   ``wrong_password`` / ``unreadable`` / ``not_cas``, or ``ok`` with its holdings
   replacing its scope's snapshot (``holdings.replace_snapshot``), or
   ``superseded`` when an equal or newer statement already holds them.

A transient Gmail failure costs that statement one attempt (``failed`` after
:data:`MAX_ATTEMPTS`); a revoked grant stops the pass and leaves the rest
pending. Nothing here logs a body, a password or a holding.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import holdings
from app.domains.finance.capture import cas_pdf, gmail_client
from app.domains.finance.capture.cas import cas_kind_for_domain, looks_like_cas
from app.domains.finance.capture.cas_parser import parse_cas_text
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCasStatement,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_PAYDAY_DAY,
    FinanceSettings,
)
from app.domains.finance.schemas import CasState

logger = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"
PASS_LIMIT = 3
MAX_ATTEMPTS = 3
# A statement's stated date further than this from the email is not believed;
# the snapshot is then dated by the email instead.
AS_OF_WINDOW_BEFORE = timedelta(days=400)
AS_OF_WINDOW_AFTER = timedelta(days=1)
# Statuses the owner sees as the CAS state (superseded/not_cas/failed are history).
_VISIBLE_STATUSES = ("pending", "needs_password", "wrong_password", "unreadable", "ok")
_RETRY_ON_PASSWORD = ("needs_password", "wrong_password")

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass
class CasReport:
    status: str = "done"  # done | busy | no_connection | reauth_required
    discovered: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def count(self, status: str) -> None:
        self.by_status[status] = self.by_status.get(status, 0) + 1


@dataclass(frozen=True)
class _Job:
    statement_id: str
    message_id: str
    received_at: datetime | None
    attachments: tuple[dict, ...]


# --- Password -----------------------------------------------------------------


async def _settings_row(db: AsyncSession, user_id: str) -> FinanceSettings | None:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    return result.scalar_one_or_none()


async def stored_password(db: AsyncSession, user_id: str) -> str | None:
    row = await _settings_row(db, user_id)
    if row is None or not row.cas_password_encrypted:
        return None
    try:
        return decrypt_secret(row.cas_password_encrypted)
    except Exception:  # noqa: BLE001 - a rotated secret reads as "no password"
        logger.warning("finance cas password cannot be decrypted user=%s", user_id)
        return None


async def set_password(db: AsyncSession, user_id: str, password: str | None) -> bool:
    """Store (or with ``None``/``""`` clear) the CAS password; ``True`` when one is set.

    Saving a password puts every statement that was waiting for one (or had the
    wrong one) back to ``pending`` so the next pass retries it.
    """
    row = await _settings_row(db, user_id)
    if row is None:
        row = FinanceSettings(
            user_id=user_id,
            payday_day=DEFAULT_PAYDAY_DAY,
            buffer_minor=DEFAULT_BUFFER_MINOR,
            currency=DEFAULT_CURRENCY,
        )
        db.add(row)
    cleaned = (password or "").strip()
    row.cas_password_encrypted = encrypt_secret(cleaned) if cleaned else None
    if cleaned:
        await db.execute(
            update(FinanceCasStatement)
            .where(
                FinanceCasStatement.user_id == user_id,
                FinanceCasStatement.status.in_(_RETRY_ON_PASSWORD),
            )
            .values(status="pending", attempts=0, note=None)
        )
    await db.flush()
    write_effect(EffectResource.finance)
    return bool(cleaned)


async def cas_state(db: AsyncSession, user_id: str) -> CasState:
    row = await _settings_row(db, user_id)
    latest = (
        (
            await db.execute(
                select(FinanceCasStatement)
                .where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status.in_(_VISIBLE_STATUSES),
                )
                .order_by(
                    FinanceCasStatement.received_at.desc(), FinanceCasStatement.created_at.desc()
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    statement_date: date | None = None
    if latest is not None:
        statement_date = latest.as_of or (latest.received_at.date() if latest.received_at else None)
    return CasState(
        cas_password_set=bool(row is not None and row.cas_password_encrypted),
        cas_status=latest.status if latest is not None else "none",
        cas_statement_date=statement_date,
    )


# --- Discovery ----------------------------------------------------------------


def _pdf_attachments(record: FinanceSourceRecord) -> tuple[dict, ...]:
    try:
        items = json.loads(record.attachments_json or "[]")
    except ValueError:
        return ()
    return tuple(
        item
        for item in items
        if isinstance(item, dict)
        and item.get("attachment_id")
        and (
            str(item.get("mime", "")).lower() == "application/pdf"
            or str(item.get("filename", "")).lower().endswith(".pdf")
        )
    )


async def discover(db: AsyncSession, user_id: str) -> int:
    """Create a ``pending`` statement row for each new CAS email; returns how many."""
    known = select(FinanceCasStatement.source_record_id).where(
        FinanceCasStatement.user_id == user_id
    )
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL_SOURCE,
            FinanceSourceRecord.parse_state.in_(("extracted", "ignored")),
            FinanceSourceRecord.attachments_json.is_not(None),
            FinanceSourceRecord.dkim_domain.is_not(None),
            FinanceSourceRecord.id.not_in(known),
        )
    )
    created = 0
    for record in result.scalars().all():
        cas_kind = cas_kind_for_domain(record.dkim_domain)
        if cas_kind is None or not looks_like_cas(record.kind, record.subject):
            continue
        if not _pdf_attachments(record):
            continue
        db.add(
            FinanceCasStatement(
                user_id=user_id,
                source_record_id=record.id,
                cas_kind=cas_kind,
                status="pending",
                received_at=record.received_at,
            )
        )
        created += 1
    if created:
        await db.flush()
    return created


# --- The pass -----------------------------------------------------------------


def _bounded_as_of(value: date | None, received_at: datetime | None) -> date | None:
    if received_at is None:
        return value
    received = received_at.date()
    if (
        value is not None
        and received - AS_OF_WINDOW_BEFORE <= value <= received + AS_OF_WINDOW_AFTER
    ):
        return value
    return received


async def _finish(
    db: AsyncSession, user_id: str, statement_id: str, status: str, note: str
) -> FinanceCasStatement | None:
    statement = await db.get(FinanceCasStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return None
    statement.status = status
    statement.note = note[:255]
    statement.processed_at = _utcnow()
    await db.flush()
    write_effect(EffectResource.finance)
    return statement


async def _note_failure(db: AsyncSession, user_id: str, statement_id: str, error: str) -> None:
    statement = await db.get(FinanceCasStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return
    statement.attempts = (statement.attempts or 0) + 1
    if statement.attempts >= MAX_ATTEMPTS:
        statement.status = "failed"
        statement.note = f"Gmail would not return the statement ({error})."[:255]
        statement.processed_at = _utcnow()
    await db.flush()


async def _read_attachment_text(
    fetcher, token: str, job: _Job, password: str | None
) -> tuple[str | None, str | None]:
    """(text, terminal status) for the first PDF of ``job`` that reads as a CAS.

    Raises Gmail errors for the caller to translate into the attempt counter.
    """
    outcome: str | None = None
    for attachment in job.attachments:
        data = await asyncio.to_thread(
            fetcher,
            token,
            job.message_id,
            str(attachment["attachment_id"]),
            part_id=str(attachment.get("part_id") or ""),
        )
        try:
            text = await asyncio.to_thread(cas_pdf.statement_text, data, password)
        except cas_pdf.PdfPasswordRequired:
            outcome = outcome or "needs_password"
            continue
        except cas_pdf.PdfWrongPassword:
            outcome = "wrong_password"
            continue
        except cas_pdf.PdfUnreadable:
            outcome = outcome or "unreadable"
            continue
        finally:
            del data  # the bytes live only for this call
        return text, None
    return None, outcome or "unreadable"


_NOTES = {
    "needs_password": "Encrypted: save the CAS password.",  # pragma: allowlist secret
    "wrong_password": "The saved CAS password does not open it.",  # pragma: allowlist secret
    "unreadable": "The statement PDF could not be read.",
    "not_cas": "The attachment is not a consolidated account statement.",
}


async def process_statements(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=gmail_client.fetch_attachment,
    limit: int = PASS_LIMIT,
) -> CasReport:
    """One bounded holdings-import pass for one owner."""
    if user_id in _in_flight:
        return CasReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _process(db, user_id, fetcher=fetcher, limit=limit)
    finally:
        _in_flight.discard(user_id)


async def _process(db: AsyncSession, user_id: str, *, fetcher, limit: int) -> CasReport:
    report = CasReport()
    report.discovered = await discover(db, user_id)
    pending = (
        (
            await db.execute(
                select(FinanceCasStatement, FinanceSourceRecord)
                .join(
                    FinanceSourceRecord,
                    FinanceSourceRecord.id == FinanceCasStatement.source_record_id,
                )
                .where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status == "pending",
                    FinanceSourceRecord.user_id == user_id,
                )
                # Newest first: the current snapshot lands before the backlog.
                .order_by(FinanceCasStatement.received_at.desc())
                .limit(limit)
            )
        )
        .tuples()
        .all()
    )
    connection = (
        await db.execute(
            select(FinanceGmailConnection).where(FinanceGmailConnection.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not pending or connection is None or connection.status != "active":
        await db.commit()
        if pending:
            report.status = "no_connection"
        return report
    try:
        token = decrypt_secret(connection.refresh_token_encrypted)
    except Exception:  # noqa: BLE001 - the Gmail sync owns the reauth lifecycle
        await db.commit()
        report.status = "no_connection"
        return report
    password = await stored_password(db, user_id)
    jobs = [
        _Job(
            statement_id=statement.id,
            message_id=record.external_message_id,
            received_at=record.received_at,
            attachments=_pdf_attachments(record),
        )
        for statement, record in pending
    ]
    # End the read transaction: the network call must not hold the SQLite writer.
    await db.commit()

    for job in jobs:
        try:
            text, terminal = await _read_attachment_text(fetcher, token, job, password)
        except gmail_client.GmailReauthRequired:
            report.status = "reauth_required"
            break
        except Exception as exc:  # noqa: BLE001 - one statement costs one attempt
            logger.warning(
                "finance cas fetch failed user=%s statement=%s error=%s",
                user_id,
                job.statement_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.statement_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        try:
            status = await _apply(db, user_id, job, text, terminal)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            logger.warning(
                "finance cas import failed user=%s statement=%s error=%s",
                user_id,
                job.statement_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.statement_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        report.count(status)
    logger.info(
        "finance cas import user=%s discovered=%d outcomes=%s",
        user_id,
        report.discovered,
        report.by_status,
    )
    return report


async def _apply(
    db: AsyncSession, user_id: str, job: _Job, text: str | None, terminal: str | None
) -> str:
    if terminal is not None or text is None:
        status = terminal or "unreadable"
        await _finish(db, user_id, job.statement_id, status, _NOTES[status])
        return status
    parsed = await asyncio.to_thread(parse_cas_text, text)
    if not parsed.is_cas:
        await _finish(db, user_id, job.statement_id, "not_cas", _NOTES["not_cas"])
        return "not_cas"
    if not parsed.holdings:
        # Never let a layout we cannot read wipe the snapshot we have.
        statement = await _finish(
            db, user_id, job.statement_id, "unreadable", "No holdings could be read."
        )
        if statement is not None:
            statement.unparsed_count = parsed.unparsed
        return "unreadable"
    statement = await db.get(FinanceCasStatement, job.statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return "skipped"
    statement.as_of = _bounded_as_of(parsed.as_of, job.received_at)
    statement.unparsed_count = parsed.unparsed
    statement.processed_at = _utcnow()
    replaced = await holdings.replace_snapshot(db, user_id, statement, parsed.holdings)
    if replaced:
        statement.note = (
            f"{len(parsed.holdings)} holdings read"
            + (f"; {parsed.unparsed} rows could not be verified" if parsed.unparsed else "")
            + "."
        )
    write_effect(EffectResource.finance)
    return "ok" if replaced else "superseded"


async def run_user_import(user_id: str) -> None:
    """Background target after a password save; never raises."""
    from app.core.db import async_session

    try:
        async with async_session() as db:
            await process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance cas import failed user=%s", user_id)
