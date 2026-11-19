"""The bounded Gmail evidence sync (#353), with the Google fetcher stubbed.

Pins: evidence only (never a transaction), idempotent by message id, encrypted
bodies that are never logged, a bounded resumable backfill that hands over to
incremental reads, history-expiry fallback, no network inside a write
transaction, per-user failure isolation and the scheduler job.
"""

import json
import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from app.core import scheduler as scheduler_module
from app.domains.finance.capture import evidence, gmail_client, gmail_query, gmail_service
from app.domains.finance.capture.crypto import decrypt_body, encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceTransaction

SECRET_BODY = "Rs 6,000 spent on card ending 2210 at TOIT"  # noqa: S105  # pragma: allowlist secret


# A window already at the 24-month reach: no backward extension is pending.
FULL_WINDOW = date(2024, 1, 1)


def _email(message_id="m1", *, dkim="hdfcbank.net", attachments=()):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender="HDFC Bank <alerts@hdfcbank.net>",
        subject="Transaction alert",
        received_at=datetime(2026, 11, 10, 9, 30),
        body_text=SECRET_BODY,
        dkim_domain=dkim,
        attachments=tuple(attachments),
    )


class StubFetcher:
    """A scripted ``fetch_pass``: records its calls, replays queued results."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls: list[dict] = []
        self.error: Exception | None = None

    def __call__(self, token, **kwargs):
        self.calls.append({"token": token, **kwargs})
        if self.error is not None:
            raise self.error
        return self.results.pop(0)


async def _connect(db, user_id, *, backfill_window_start=date(2026, 5, 16), **extra):
    connection = FinanceGmailConnection(
        user_id=user_id,
        email="money@example.com",
        refresh_token_encrypted=encrypt_secret("refresh-token-1"),
        scopes=" ".join(gmail_client.GMAIL_SCOPES),
        status="active",
        connected_at=datetime.now(UTC).replace(tzinfo=None),
        backfill_window_start=backfill_window_start,
        **extra,
    )
    db.add(connection)
    await db.flush()
    return connection


async def _records(db):
    return (
        (await db.execute(select(FinanceSourceRecord).order_by(FinanceSourceRecord.created_at)))
        .scalars()
        .all()
    )


async def test_backfill_pass_stores_encrypted_pending_evidence_and_books_nothing(db, sample_user):
    conn = await _connect(db, sample_user.id)
    pdf = gmail_client.AttachmentMeta("att-1", "CAS.pdf", 2048, "application/pdf")
    fetcher = StubFetcher(
        gmail_client.FetchResult(
            emails=[_email("m1", attachments=[pdf]), _email("m2", dkim=None)],
            page_token="t1",
            history_id="900",
            listed=2,
        )
    )

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert report.status == "synced" and report.mode == "backfill"
    assert report.stored == 2 and report.duplicates == 0
    records = {record.external_message_id: record for record in await _records(db)}
    first = records["m1"]
    assert first.source == "gmail"
    assert first.sender == "HDFC Bank <alerts@hdfcbank.net>"
    assert first.subject == "Transaction alert"
    assert first.dkim_domain == "hdfcbank.net"
    assert records["m2"].dkim_domain is None
    assert first.parse_state == "pending" and first.parsed_at is None
    assert (
        first.raw_body_encrypted is not None
        and SECRET_BODY.encode() not in first.raw_body_encrypted
    )
    assert decrypt_body(first.raw_body_encrypted) == SECRET_BODY
    assert json.loads(first.attachments_json) == [
        {
            "attachment_id": "att-1",
            "filename": "CAS.pdf",
            "size": 2048,
            "mime": "application/pdf",
            "part_id": "",
        }
    ]
    assert records["m2"].attachments_json is None

    # Evidence only: nothing is booked or staged from email in this ticket.
    assert (await db.execute(select(func.count(FinanceTransaction.id)))).scalar_one() == 0
    assert (await db.execute(select(func.count(FinanceCaptureCandidate.id)))).scalar_one() == 0

    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_page_token == "t1"
    assert refreshed.backfill_state == "running"
    assert refreshed.backfill_imported == 2
    assert refreshed.history_id == "900"
    assert refreshed.last_synced_at is not None and refreshed.last_sync_error is None


async def test_the_pass_arguments_are_bounded_and_use_the_composed_query(db, sample_user):
    await _connect(db, sample_user.id)
    fetcher = StubFetcher(gmail_client.FetchResult(emails=[], backfill_done=True, history_id="1"))

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    call = fetcher.calls[0]
    assert call["token"] == "refresh-token-1"  # noqa: S105
    assert call["mode"] == "backfill" and call["page_token"] is None
    assert call["query"].startswith("after:2026/05/16 (from:(")
    assert call["max_messages"] == gmail_client.DEFAULT_MAX_MESSAGES == 200
    assert call["known_ids"] == set()


async def test_backfill_resumes_then_hands_over_to_incremental(db, sample_user):
    conn = await _connect(db, sample_user.id, backfill_window_start=FULL_WINDOW)
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[_email("m1")], page_token="t1", history_id="900"),
        gmail_client.FetchResult(
            emails=[_email("m2")], page_token=None, history_id="900", backfill_done=True
        ),
        gmail_client.FetchResult(emails=[_email("m3")], history_id="950"),
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    second = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert second.backfill_done is True
    assert fetcher.calls[1]["page_token"] == "t1"
    assert fetcher.calls[1]["known_ids"] == {"m1"}

    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_state == "done" and refreshed.backfill_page_token is None
    assert refreshed.history_id == "900"

    third = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert third.mode == "incremental" and third.stored == 1
    assert fetcher.calls[2]["mode"] == "incremental"
    assert fetcher.calls[2]["history_id"] == "900"
    assert fetcher.calls[2]["page_token"] is None
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.history_id == "950"
    assert refreshed.backfill_imported == 2  # incremental rows are not backfill rows


async def test_resync_is_idempotent_by_message_id(db, sample_user):
    await _connect(
        db, sample_user.id, backfill_window_start=FULL_WINDOW, backfill_state="done", history_id="1"
    )
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[_email("m1")], history_id="2"),
        # a fetcher that ignored known_ids (or a lost race) must still not duplicate
        gmail_client.FetchResult(emails=[_email("m1"), _email("m4")], history_id="3"),
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert report.stored == 1 and report.duplicates == 1
    assert sorted(r.external_message_id for r in await _records(db)) == ["m1", "m4"]


async def test_expired_history_falls_back_to_a_bounded_query_rescan(db, sample_user):
    last_sync = datetime(2026, 11, 1, 8, 0)
    conn = await _connect(
        db,
        sample_user.id,
        backfill_window_start=FULL_WINDOW,
        backfill_state="done",
        history_id="1",
        history_synced_at=last_sync,
        last_synced_at=last_sync,
        backfill_imported=5,
    )
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[], history_id="950", history_expired=True),
        gmail_client.FetchResult(
            emails=[_email("m9")], page_token=None, history_id="950", backfill_done=True
        ),
    )

    first = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert first.mode == "incremental"
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_state == "running"
    assert refreshed.backfill_window_start == FULL_WINDOW  # the reported window stays
    assert refreshed.rescan_from == last_sync.date() - timedelta(days=1)
    assert refreshed.history_id == "950"

    second = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert second.mode == "backfill" and second.stored == 1
    assert fetcher.calls[1]["query"].startswith("after:2026/10/31 ")
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_state == "done" and refreshed.backfill_imported == 6
    assert refreshed.rescan_from is None and refreshed.backfill_window_start == FULL_WINDOW


async def test_invalid_grant_flips_to_reauth_required_and_stops_syncing(db, sample_user):
    conn = await _connect(db, sample_user.id)
    fetcher = StubFetcher()
    fetcher.error = gmail_client.GmailReauthRequired("invalid_grant")

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert report.status == "reauth_required"
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.status == "reauth_required"
    assert "invalid_grant" in (refreshed.last_sync_error or "")

    again = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert again.status == "reauth_required"
    assert len(fetcher.calls) == 1  # no Google call while re-consent is pending


async def test_an_undecryptable_token_asks_for_reauth(db, sample_user):
    conn = await _connect(db, sample_user.id)
    conn.refresh_token_encrypted = b"not-a-fernet-token"
    await db.flush()
    fetcher = StubFetcher()

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert report.status == "reauth_required" and fetcher.calls == []
    assert (await db.get(FinanceGmailConnection, conn.id)).status == "reauth_required"


async def test_a_transient_failure_keeps_the_cursor_and_records_the_error(db, sample_user):
    conn = await _connect(db, sample_user.id, backfill_page_token="t5", history_id="900")
    fetcher = StubFetcher()
    fetcher.error = gmail_client.GmailCaptureError("messages.list failed: HTTP 503")

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert report.status == "failed"
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.status == "active"
    assert refreshed.backfill_page_token == "t5" and refreshed.history_id == "900"
    assert "503" in (refreshed.last_sync_error or "")
    assert refreshed.last_synced_at is None


async def test_no_network_call_runs_inside_a_write_transaction(db, sample_user):
    await _connect(db, sample_user.id)
    seen: list[bool] = []

    def fetcher(token, **kwargs):  # noqa: ARG001
        seen.append(db.in_transaction())
        return gmail_client.FetchResult(emails=[], backfill_done=True, history_id="1")

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert seen == [False]


async def test_bodies_are_never_logged(db, sample_user, caplog):
    await _connect(db, sample_user.id)
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[_email("m1")], page_token="t1", history_id="9")
    )
    with caplog.at_level(logging.DEBUG):
        await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert SECRET_BODY not in caplog.text
    assert "TOIT" not in caplog.text


async def test_without_a_connection_nothing_runs(db, sample_user):
    fetcher = StubFetcher()
    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert report.status == "disconnected" and fetcher.calls == []


async def test_a_concurrent_pass_for_the_same_owner_is_skipped(db, sample_user):
    await _connect(db, sample_user.id)
    fetcher = StubFetcher()
    gmail_service._in_flight.add(sample_user.id)
    try:
        report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    finally:
        gmail_service._in_flight.discard(sample_user.id)
    assert report.status == "busy" and fetcher.calls == []


# --- Scheduler ----------------------------------------------------------------


async def test_sync_all_connections_isolates_per_user_failures(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import db as db_module
    from tests.conftest import test_session

    async with test_session() as session:
        from app.core.models import User

        users = [User(email=f"u{i}@e.com", password_hash="x", name="U") for i in range(3)]
        session.add_all(users)
        await session.flush()
        for user in users:
            session.add(
                FinanceGmailConnection(
                    user_id=user.id,
                    email="a@e.com",
                    refresh_token_encrypted=encrypt_secret("t"),
                    scopes="s",
                    status="active",
                )
            )
        # a reauth_required connection is never swept
        extra = User(email="r@e.com", password_hash="x", name="R")
        session.add(extra)
        await session.flush()
        session.add(
            FinanceGmailConnection(
                user_id=extra.id,
                email="r@e.com",
                refresh_token_encrypted=encrypt_secret("t"),
                scopes="s",
                status="reauth_required",
            )
        )
        await session.commit()
        user_ids = [user.id for user in users]

    @asynccontextmanager
    async def factory():
        async with test_session() as session:
            yield session

    seen: list[str] = []

    async def fake_sync_user(db, user_id, **kwargs):  # noqa: ARG001
        seen.append(user_id)
        if user_id == user_ids[1]:
            raise RuntimeError("boom")
        return gmail_service.SyncReport(status="synced", stored=2)

    monkeypatch.setattr(db_module, "async_session", factory)
    monkeypatch.setattr(gmail_service, "sync_user", fake_sync_user)

    summary = await gmail_service.sync_all_connections()

    assert sorted(seen) == sorted(user_ids)
    assert summary == {"users": 2, "stored": 4, "failed": 1}


async def test_scheduler_job_is_registered_every_ten_minutes_and_swallows_errors(monkeypatch):
    scheduler_module.register_jobs()
    job = scheduler_module.scheduler.get_job("finance_gmail_sync")
    assert job is not None
    assert str(job.trigger.fields[job.trigger.FIELD_NAMES.index("minute")]) == "*/10"
    assert job.max_instances == 1

    async def boom():
        raise RuntimeError("down")

    monkeypatch.setattr(gmail_service, "sync_all_connections", boom)
    await scheduler_module._finance_gmail_sync_job()  # must not raise


# --- review hardening ----------------------------------------------------------


async def test_incremental_window_follows_the_watermark_not_the_last_pass(db, sample_user):
    # A capped history pass advances last_synced_at but must not move the window.
    await _connect(
        db,
        sample_user.id,
        backfill_window_start=FULL_WINDOW,
        backfill_state="done",
        history_id="800",
        history_synced_at=datetime(2026, 11, 3, 10, 0),
    )
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[_email("m1")], history_id="850", history_drained=False),
        gmail_client.FetchResult(emails=[_email("m2")], history_id="900", history_drained=True),
        gmail_client.FetchResult(emails=[], history_id="900", history_drained=True),
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    conn = await gmail_service.get_connection(db, sample_user.id)
    assert conn.history_id == "850" and conn.history_synced_at == datetime(2026, 11, 3, 10, 0)

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fetcher.calls[1]["since"] == date(2026, 11, 2)  # still anchored before the backlog
    conn = await gmail_service.get_connection(db, sample_user.id)
    assert conn.history_id == "900" and conn.history_synced_at > datetime(2026, 11, 10)

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fetcher.calls[2]["since"] > date(2026, 11, 2)  # the window moved only once drained
    assert sorted(r.external_message_id for r in await _records(db)) == ["m1", "m2"]


async def test_a_reauth_gap_does_not_shrink_the_incremental_window(db, sample_user):
    conn = await _connect(
        db,
        sample_user.id,
        backfill_window_start=FULL_WINDOW,
        backfill_state="done",
        history_id="800",
        history_synced_at=datetime(2026, 11, 11, 6, 0),
        last_synced_at=datetime(2026, 11, 11, 6, 0),
    )
    conn.status = "reauth_required"  # five days of silence, then re-consent
    await db.flush()
    conn.status = "active"
    await db.flush()
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[], history_id="900", history_drained=True)
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert fetcher.calls[0]["since"] == date(2026, 11, 10)


async def test_a_flaky_message_holds_the_cursor_then_is_given_up_on(db, sample_user):
    conn = await _connect(db, sample_user.id, backfill_page_token="t0", history_id="9")
    flaky = gmail_client.FetchResult(
        emails=[_email("ok")], page_token="t1", history_id="9", failed_ids=("bad",)
    )
    fetcher = StubFetcher(
        flaky, flaky, flaky, gmail_client.FetchResult(emails=[], backfill_done=True)
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_page_token == "t0"  # held: the failed message is retried
    assert json.loads(refreshed.fetch_retries) == {"bad": 1}
    assert [r.external_message_id for r in await _records(db)] == ["ok"]  # the rest was kept

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert json.loads(refreshed.fetch_retries) == {"bad": 2}

    third = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert third.failed == 1 and refreshed.fetch_retries is None
    assert refreshed.backfill_page_token == "t1"  # progress resumes
    stub = next(r for r in await _records(db) if r.external_message_id == "bad")
    assert stub.parse_state == "failed" and stub.raw_body_encrypted is None


async def test_sync_errors_are_logged_without_exception_text(db, sample_user, caplog):
    await _connect(db, sample_user.id)
    fetcher = StubFetcher()
    fetcher.error = RuntimeError(f"INSERT params ({SECRET_BODY})")
    with caplog.at_level(logging.DEBUG):
        report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert report.status == "failed"
    assert SECRET_BODY not in caplog.text


# --- The 24-month backward extension (#523) ------------------------------------


def _today() -> date:
    return datetime.now(UTC).date()


async def test_an_existing_done_connection_starts_the_bank_only_extension(db, sample_user):
    conn = await _connect(db, sample_user.id, backfill_state="done", history_id="900")
    fetcher = StubFetcher(gmail_client.FetchResult(emails=[], page_token="t1", history_id="900"))

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    call = fetcher.calls[0]
    window_start = _today() - gmail_service.BACKFILL_WINDOW
    assert report.mode == "backfill" and call["mode"] == "backfill"
    assert call["page_token"] is None
    assert call["max_messages"] == gmail_client.DEFAULT_MAX_MESSAGES
    assert call["query"] == gmail_query.build_extension_query(window_start, date(2026, 5, 16))
    status = await gmail_service.get_status(db, sample_user.id)
    assert status.backfill.window_start == window_start
    assert status.backfill.state == "running"
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_extend_before == date(2026, 5, 16)


async def test_the_extension_spreads_over_passes_and_loses_nothing(db, sample_user):
    watermark = datetime(2026, 11, 3, 10, 0)
    conn = await _connect(
        db, sample_user.id, backfill_state="done", history_id="900", history_synced_at=watermark
    )
    fetcher = StubFetcher(
        gmail_client.FetchResult(emails=[_email("m1")], page_token="t1", history_id="999"),
        gmail_client.FetchResult(emails=[_email("m2")], page_token="t2", history_id="999"),
        gmail_client.FetchResult(
            emails=[_email("m3")], page_token=None, history_id="999", backfill_done=True
        ),
        gmail_client.FetchResult(emails=[_email("m4")], history_id="950", history_drained=True),
        gmail_client.FetchResult(emails=[], history_id="950", history_drained=True),
    )

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    third = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert fetcher.calls[1]["page_token"] == "t1"
    assert fetcher.calls[2]["page_token"] == "t2"
    assert fetcher.calls[0]["query"] == fetcher.calls[1]["query"] == fetcher.calls[2]["query"]
    assert third.backfill_done is True
    refreshed = await db.get(FinanceGmailConnection, conn.id)
    assert refreshed.backfill_state == "done" and refreshed.backfill_extend_before is None
    # Backfill passes never advance the incremental watermark.
    assert refreshed.history_id == "900" and refreshed.history_synced_at == watermark

    fourth = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fourth.mode == "incremental"
    assert fetcher.calls[3]["history_id"] == "900"
    assert fetcher.calls[3]["since"] == date(2026, 11, 2)  # from the original watermark

    fifth = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fifth.mode == "incremental"  # the extension runs exactly once
    assert fetcher.calls[4]["mode"] == "incremental"


async def test_the_extension_is_idempotent_over_stored_evidence(db, sample_user):
    await _connect(db, sample_user.id, backfill_state="done", history_id="900")
    await evidence.store_email(db, sample_user.id, _email("m1"))
    stored = (await _records(db))[0]
    stored.parse_state = "extracted"
    await db.flush()
    fetcher = StubFetcher(
        gmail_client.FetchResult(
            emails=[_email("m1"), _email("m2")], history_id="900", backfill_done=True
        )
    )

    report = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)

    assert fetcher.calls[0]["known_ids"] == {"m1"}
    assert report.stored == 1 and report.duplicates == 1
    records = {r.external_message_id: r for r in await _records(db)}
    assert sorted(records) == ["m1", "m2"]
    assert records["m1"].parse_state == "extracted"


async def test_a_new_connection_backfills_broadly_then_extends(db, sample_user, monkeypatch):
    class Creds:
        refresh_token = "rt"  # noqa: S105
        scopes = list(gmail_client.GMAIL_SCOPES)

    monkeypatch.setattr(gmail_client, "exchange_code", lambda code: Creds())
    monkeypatch.setattr(gmail_client, "fetch_account_email", lambda creds: "new@example.com")
    conn = await gmail_service.connect(db, sample_user.id, "code")
    assert conn.backfill_extend_before is None
    broad_start = _today() - gmail_service.BROAD_QUERY_WINDOW
    assert conn.backfill_window_start == broad_start

    fetcher = StubFetcher(
        gmail_client.FetchResult(
            emails=[_email("m1")], page_token=None, history_id="500", backfill_done=True
        ),
        gmail_client.FetchResult(
            emails=[_email("m2")], page_token=None, history_id="500", backfill_done=True
        ),
        gmail_client.FetchResult(emails=[], history_id="500", history_drained=True),
    )
    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fetcher.calls[0]["query"] == gmail_query.build_query(broad_start)

    await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert fetcher.calls[1]["mode"] == "backfill"
    assert fetcher.calls[1]["query"] == gmail_query.build_extension_query(
        _today() - gmail_service.BACKFILL_WINDOW, broad_start
    )

    third = await gmail_service.sync_user(db, sample_user.id, fetcher=fetcher)
    assert third.mode == "incremental"
    assert fetcher.calls[2]["history_id"] == "500"
