"""#544 T4: Amazon Pay mail is re-read once over the import window, per owner."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.core import db as db_module
from app.domains.finance.capture import gmail_client, gmail_query, gmail_service, processor
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import (
    FinanceGmailConnection,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from tests.conftest import test_session as session_factory


def _mail(message_id, dkim="amazonpay.in"):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender="Amazon Pay India <no-reply@amazonpay.in>",
        subject="Payment successful",
        received_at=datetime(2026, 11, 23, 9, 30),
        body_text="You paid Rs. 488.31 to IRCTC",
        dkim_domain=dkim,
        attachments=(),
    )


class Fetcher:
    """Incremental passes return nothing; the Amazon Pay query returns scripted pages."""

    def __init__(self, *pages):
        self.pages = list(pages)
        self.calls: list[dict] = []

    def __call__(self, token, **kwargs):
        self.calls.append(kwargs)
        if kwargs["query"].endswith("from:(amazonpay)"):
            return self.pages.pop(0)
        return gmail_client.FetchResult(emails=[], history_id="900", history_drained=True)

    def reads(self):
        return [c for c in self.calls if c["query"].endswith("from:(amazonpay)")]


@pytest.fixture
def sweep(monkeypatch):
    """The scheduler's sync pass, with a fake Gmail fetcher and no model call."""

    @asynccontextmanager
    async def factory():
        async with session_factory() as session:
            yield session

    async def no_processing(db, user_id):  # noqa: ARG001
        return None

    monkeypatch.setattr(db_module, "async_session", factory)
    monkeypatch.setattr(processor, "run_after_sync", no_processing)

    async def run(fetcher):
        monkeypatch.setattr(gmail_client, "fetch_pass", fetcher)
        return await gmail_service.sync_all_connections()

    return run


async def _connect(db, user_id):
    conn = FinanceGmailConnection(
        user_id=user_id,
        email="money@example.com",
        refresh_token_encrypted=encrypt_secret("refresh-token-1"),
        scopes=" ".join(gmail_client.GMAIL_SCOPES),
        status="active",
        connected_at=datetime.now(UTC).replace(tzinfo=None),
        backfill_window_start=date(2024, 1, 1),
        backfill_state="done",
        history_id="900",
    )
    db.add(conn)
    await db.commit()


async def _ids(db):
    rows = (await db.execute(select(FinanceSourceRecord.external_message_id))).scalars().all()
    return sorted(rows)


async def test_amazon_pay_mail_is_fetched_once_through_the_sync_pass(db, sample_user, sweep):
    await _connect(db, sample_user.id)
    fetcher = Fetcher(
        gmail_client.FetchResult(
            emails=[_mail("ap1"), _mail("ap2")], page_token="p2", history_id="900"
        ),
        gmail_client.FetchResult(emails=[_mail("ap3")], page_token=None, history_id="900"),
    )

    await sweep(fetcher)
    assert await _ids(db) == ["ap1", "ap2"]  # one capped page per pass
    await sweep(fetcher)
    assert await _ids(db) == ["ap1", "ap2", "ap3"]

    reads = fetcher.reads()
    window = datetime.now(UTC).date() - gmail_service.BACKFILL_WINDOW
    assert reads[0]["query"] == gmail_query.build_amazon_pay_query(window)
    assert reads[0]["page_token"] is None and reads[1]["page_token"] == "p2"

    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.source == gmail_service.AMAZON_PAY_SOURCE
            )
        )
    ).scalar_one()
    assert marker.watermark == "done"

    # Re-running adds nothing and never asks Gmail for Amazon Pay mail again.
    before = len(fetcher.reads())
    await sweep(fetcher)
    await sweep(fetcher)
    assert await _ids(db) == ["ap1", "ap2", "ap3"]
    assert len(fetcher.reads()) == before


async def test_already_stored_mail_is_skipped_and_the_read_is_not_repeated(db, sample_user, sweep):
    await _connect(db, sample_user.id)
    fetcher = Fetcher(gmail_client.FetchResult(emails=[_mail("ap1")], history_id="900"))
    await sweep(fetcher)

    again = Fetcher(gmail_client.FetchResult(emails=[_mail("ap1")], history_id="900"))
    await sweep(again)
    assert await _ids(db) == ["ap1"]
    assert not again.reads()
