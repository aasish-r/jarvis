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
from app.domains.finance.capture import mail_client, pipeline, service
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


# --- Review remediation: token decrypt, savepoint and cap watermark ----------


async def test_undecryptable_stored_token_flips_to_reauth(db, sample_user):
    user_id = sample_user.id
    connection = await _setup(db, user_id)
    connection.refresh_token_encrypted = b"not-a-fernet-token"
    await db.flush()

    calls: list[tuple] = []

    def fetcher(*args):  # noqa: ARG001
        calls.append(args)
        raise AssertionError("the fetcher must not run without a usable token")

    report = await service.sync_user(db, user_id, fetcher=fetcher)

    assert report.status == "reauth_required"
    assert calls == []
    refreshed = await db.get(FinanceMailConnection, connection.id)
    assert refreshed is not None and refreshed.status == "reauth_required"


async def test_one_failed_message_does_not_strand_the_pass(db, sample_user, monkeypatch):
    user_id = sample_user.id
    await _setup(db, user_id)
    await finance_service.create_account(
        db,
        user_id,
        {"name": "ICICI", "kind": "credit_card", "last4": "1234", "balance_minor": 0},
    )
    original = pipeline.ingest_email

    async def flaky_ingest(db_session, owner_id, email):
        if email.message_id == fixtures.HDFC_CARD_SPEND.message_id:
            from sqlalchemy.exc import IntegrityError

            db_session.add(
                FinanceTransaction(
                    user_id=owner_id,
                    occurred_on=fixtures.RECEIVED.date(),
                    amount_minor=1,
                    my_share_minor=1,
                )
            )
            raise IntegrityError("INSERT", {}, Exception("simulated constraint"))
        return await original(db_session, owner_id, email)

    monkeypatch.setattr(pipeline, "ingest_email", flaky_ingest)

    def fetcher(token, label, watermark):  # noqa: ARG001
        return mail_client.FetchResult(
            emails=[fixtures.HDFC_CARD_SPEND, fixtures.ICICI_CARD_SPEND],
            watermark="history-200",
        )

    report = await service.sync_user(db, user_id, fetcher=fetcher)

    assert report.status == "synced"
    assert report.messages == 2
    assert report.failed == 1
    assert report.posted == 1  # the second message still booked and committed
    cursor = await _cursor(db, user_id)
    assert cursor.watermark == "history-200"


def test_capped_history_pass_advances_at_the_record_boundary():
    from types import SimpleNamespace

    records = [
        {
            "id": "2",
            "messagesAdded": [
                {"message": {"id": "m1", "labelIds": ["L"]}},
                {"message": {"id": "m2", "labelIds": ["L"]}},
            ],
        }
    ]

    class _Exec:
        def execute(self):
            return {"history": records, "nextPageToken": None}

    class _History:
        def list(self, **kwargs):  # noqa: ARG002
            return _Exec()

    fake = SimpleNamespace(users=lambda: SimpleNamespace(history=lambda: _History()))

    ids, watermark, hit_cap = mail_client._message_ids_from_history(
        fake, "start", "current", "L", 1
    )

    assert hit_cap is True
    # Return the whole boundary record and advance to its id, so the next pass
    # starts past it instead of re-reading the same ids forever (livelock guard).
    assert ids == ["m1", "m2"]
    assert watermark == "2"


def test_oversized_history_record_converges_in_two_passes(monkeypatch):
    ids = [f"m{i}" for i in range(25)]
    state = {"calls": 0}

    class _Exec:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            return self.payload

    class _History:
        def list(self, **kwargs):  # noqa: ARG002
            state["calls"] += 1
            if state["calls"] == 1:
                return _Exec(
                    {
                        "history": [
                            {
                                "id": "5",
                                "messagesAdded": [
                                    {"message": {"id": mid, "labelIds": ["L"]}} for mid in ids
                                ],
                            }
                        ],
                        "nextPageToken": None,
                    }
                )
            return _Exec({"history": [], "nextPageToken": None})

    class _Service:
        def users(self):
            return self

        def getProfile(self, **kwargs):  # noqa: ARG002, N802 — mirrors the Google client API
            return _Exec({"emailAddress": "a@b.example", "historyId": "6"})

        def history(self):
            return _History()

    monkeypatch.setattr(mail_client, "credentials_from_refresh_token", lambda token: object())
    monkeypatch.setattr(mail_client, "_build_service", lambda creds: _Service())
    monkeypatch.setattr(mail_client, "_resolve_label_id", lambda service, label: "L")
    monkeypatch.setattr(
        mail_client,
        "_fetch_message",
        lambda service, message_id, label_id: fixtures._email(
            message_id,
            "HDFC Bank <alerts@hdfcbank.net>",
            "Transaction alert on your HDFC Bank Credit Card",
            fixtures.HDFC_CARD_SPEND.body_text,
        ),
    )

    first = mail_client.fetch_new_emails("token", "Jarvis/Finance", "1", max_messages=20)
    assert len(first.emails) == 25  # the oversized record is fetched whole
    assert first.watermark == "5"
    assert {email.message_id for email in first.emails} == set(ids)

    second = mail_client.fetch_new_emails(
        "token", "Jarvis/Finance", first.watermark, max_messages=20
    )
    assert second.emails == []
    assert second.watermark == "6"  # advanced past the record; no livelock
