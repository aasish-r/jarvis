"""Immutable email evidence: one Gmail message becomes one source record.

Evidence only. Nothing here books, stages or parses anything: the record is
written ``pending`` and the extraction pipeline (#354) moves it to
``extracted`` / ``ignored`` / ``failed``. The body is Fernet-encrypted through
the capture seam, never logged, and never mutated; the unique
(owner, source, message id) identity makes re-syncs idempotent.
"""

from __future__ import annotations

import json
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture.crypto import encrypt_body
from app.domains.finance.capture.gmail_client import FetchedEmail
from app.domains.finance.capture.models import FinanceSourceRecord

GMAIL_SOURCE = "gmail"


def gmail_message_url(source: str, connected_email: str | None, message_id: str) -> str | None:
    """Link that opens one stored Gmail message in Gmail web, else ``None``.

    ``#all/<id>`` with the Gmail API message id (the stored ``external_message_id``): the RFC 822
    ``Message-ID`` header is not kept (only the decoded body is stored, encrypted), and fetching
    it would need a new Gmail call. ``authuser`` pins the connected finance mailbox for owners
    signed in to several Google accounts. No link for non-Gmail sources, without a connection
    (disconnect deletes it), or without an id.
    """
    if source != GMAIL_SOURCE or not connected_email or not message_id:
        return None
    return (
        f"https://mail.google.com/mail/?authuser={quote(connected_email, safe='')}"
        f"#all/{quote(message_id, safe='')}"
    )


async def stored_message_ids(db: AsyncSession, user_id: str) -> set[str]:
    """Gmail message ids already kept as evidence (skipped on re-sync)."""
    result = await db.execute(
        select(FinanceSourceRecord.external_message_id).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL_SOURCE,
        )
    )
    return set(result.scalars().all())


def attachments_json(email: FetchedEmail) -> str | None:
    if not email.attachments:
        return None
    return json.dumps(
        [
            {
                "attachment_id": item.attachment_id,
                "filename": item.filename,
                "size": item.size,
                "mime": item.mime,
                "part_id": item.part_id,
            }
            for item in email.attachments
        ]
    )


async def store_email(db: AsyncSession, user_id: str, email: FetchedEmail) -> bool:
    """Write one evidence row; ``False`` when the message was already stored.

    The caller wraps this in a savepoint and treats ``IntegrityError`` (a lost
    race on the unique identity, scheduler pass vs. manual sync) as "already
    stored", so only this row rolls back.
    """
    existing = await db.execute(
        select(FinanceSourceRecord.id).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL_SOURCE,
            FinanceSourceRecord.external_message_id == email.message_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        return False
    db.add(
        FinanceSourceRecord(
            user_id=user_id,
            source=GMAIL_SOURCE,
            external_message_id=email.message_id,
            sender=email.sender or None,
            subject=email.subject or None,
            received_at=email.received_at,
            raw_body_encrypted=encrypt_body(email.body_text),
            dkim_domain=email.dkim_domain,
            parse_state="pending",
            attachments_json=attachments_json(email),
        )
    )
    await db.flush()
    return True


async def store_failed_stub(db: AsyncSession, user_id: str, message_id: str) -> None:
    """Record a message Gmail repeatedly refused to return, so it is skipped from now on."""
    db.add(
        FinanceSourceRecord(
            user_id=user_id,
            source=GMAIL_SOURCE,
            external_message_id=message_id,
            parse_state="failed",
            parse_note="Gmail would not return this message.",
        )
    )
    await db.flush()
