"""The capped, watermark-driven sync pass and the scheduler entry point (#330).

The Gmail read is injected as a fake fetcher, so these tests pin the pass's
contract: it advances the cursor, is idempotent on replay, keeps the last
watermark on failure, and never lets one failed message or pass crash the
scheduler.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.core import scheduler
from app.domains.finance import service as finance_service
from app.domains.finance.capture import mail_client, service
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import (
    FinanceImportCursor,
    FinanceMailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_capture_fixtures as fixtures


async def _setup(db, user_id):
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db,
        user_id,
        {"name": "Infinia", "kind": "credit_card", "last4": "2210", "balance_minor": 0},
    )
    connection = FinanceMailConnection(
        user_id=user_id,
        email="money@example.com",
        refresh_token_encrypted=encrypt_secret("refresh-token-1"),
        scopes=" ".join(mail_client.GMAIL_SCOPES),
        label=service.CAPTURE_LABEL,
        status="active",
        connected_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(connection)
    await db.flush()
    return connection


async def _cursor(db, user_id) -> FinanceImportCursor:
    result = await db.execute(
        select(FinanceImportCursor).where(FinanceImportCursor.user_id == user_id)
    )
    return result.scalar_one()


async def test_sync_advances_the_watermark_and_ingests_one_pass(db, sample_user):
    user_id = sample_user.id
    await _setup(db, user_id)
    calls: list[tuple] = []

    def fetcher(token, label, watermark):
        calls.append((token, label, watermark))
        return mail_client.FetchResult(emails=[fixtures.HDFC_CARD_SPEND], watermark="history-100")

    first = await service.sync_user(db, user_id, fetcher=fetcher)

    assert first.status == "synced"
    assert first.messages == 1
    assert first.posted == 1
    assert calls[0][0] == "refresh-token-1"
    assert calls[0][1] == service.CAPTURE_LABEL
    assert calls[0][2] is None
    cursor = await _cursor(db, user_id)
    assert cursor.watermark == "history-100"
    assert cursor.last_synced_at is not None
    assert cursor.last_error is None
    assert len(list((await db.execute(select(FinanceSourceRecord))).scalars())) == 1
    assert len(list((await db.execute(select(FinanceTransaction))).scalars())) == 1

    # A replay from the new watermark ingests nothing new and keeps counts stable.
    def empty_fetcher(token, label, watermark):  # noqa: ARG001
        calls.append((token, label, watermark))
        return mail_client.FetchResult(emails=[], watermark="history-100")

    second = await service.sync_user(db, user_id, fetcher=empty_fetcher)
    assert second.messages == 0
    assert second.posted == 0
    assert calls[-1][2] == "history-100"
    assert len(list((await db.execute(select(FinanceTransaction))).scalars())) == 1


async def test_sync_keeps_the_last_watermark_on_a_transient_failure(db, sample_user):
    user_id = sample_user.id
    await _setup(db, user_id)
    cursor = await service._get_or_create_cursor(db, user_id)
    cursor.watermark = "history-50"
    await db.flush()

    def failing(token, label, watermark):  # noqa: ARG001
        raise mail_client.GmailCaptureError("upstream timeout")

    report = await service.sync_user(db, user_id, fetcher=failing)

    assert report.status == "failed"
    refreshed = await _cursor(db, user_id)
    assert refreshed.watermark == "history-50"
    assert "upstream timeout" in (refreshed.last_error or "")
    connection = (
        await db.execute(
            select(FinanceMailConnection).where(FinanceMailConnection.user_id == sample_user.id)
        )
    ).scalar_one()
    assert connection.status == "active"  # transient failures do not force reauth
    assert "upstream timeout" in (connection.last_sync_error or "")


async def test_sync_does_nothing_for_a_disconnected_owner(db, sample_user):
    report = await service.sync_user(db, sample_user.id, fetcher=lambda *a: None)
    assert report.status == "disconnected"


async def test_scheduler_job_runs_the_pass_and_swallows_failures(monkeypatch):
    calls: list[int] = []

    async def fake_sync() -> dict[str, int]:
        calls.append(1)
        return {"users": 1}

    monkeypatch.setattr(service, "sync_all_connections", fake_sync)
    await scheduler._finance_gmail_sync_job()
    assert calls == [1]

    async def failing() -> dict[str, int]:
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "sync_all_connections", failing)
    await scheduler._finance_gmail_sync_job()  # must not raise
