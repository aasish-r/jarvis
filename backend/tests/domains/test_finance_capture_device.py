"""Android device capture ingest (#331): auth, idempotency, staging, contract.

The contract fixture is the same JSON file the Kotlin filter/parser test reads,
so an allowlist or extraction drift between phone and server fails a suite. No
test touches the network: the device route is exercised through the authenticated
ASGI client and the JWT side uses the normal register endpoint.
"""

from __future__ import annotations

from datetime import UTC, datetime

import bcrypt
import pytest
from sqlalchemy import func, select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from app.domains.finance.capture.parsers import parse_device_capture
from app.domains.finance.models import FinanceTransaction
from app.domains.wellbeing.models import WellbeingDevice
from tests.domains import finance_capture_fixtures as fixtures

DEVICE_CREDENTIAL = "device-test-value"
PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
INGEST_URL = "/api/finance/device/ingest"


@pytest.fixture
async def auth(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "phone-capture@example.com", "password": PASSWORD, "name": "Money"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _pair_device(db, user_id: str, *, name: str = "Pixel") -> dict[str, str]:
    device = WellbeingDevice(
        user_id=user_id,
        name=name,
        token_hash=bcrypt.hashpw(DEVICE_CREDENTIAL.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    return {"Authorization": f"Bearer {device.id}.{DEVICE_CREDENTIAL}"}


def _item(
    *,
    external_id: str = "device-item-1",
    sender: str = "com.google.android.apps.nbu.paisa.user",
    title: str | None = "Payment successful",
    body: str = "You paid ₹250.00 to Swiggy via Google Pay.",
    posted_at_ms: int = 1_793_404_800_000,
    stage_only: bool = False,
) -> dict:
    return {
        "external_id": external_id,
        "sender": sender,
        "title": title,
        "body": body,
        "posted_at_ms": posted_at_ms,
        "stage_only": stage_only,
    }


def _batch(source: str = "phone", items: list[dict] | None = None) -> dict:
    return {"batch_version": 1, "source": source, "items": items or [_item()]}


# --- Shared client/server contract -------------------------------------------


def test_contract_cases_parse_identically():
    """Every contract case's authoritative server parse matches its expectation."""
    contract = fixtures.load_device_contract()
    assert contract["version"] == 1
    assert len(contract["cases"]) >= 10

    for case in contract["cases"]:
        expected = case["expect"]["parse"]
        parsed = parse_device_capture(case["source"], case["sender"], case["title"], case["body"])
        if expected is None:
            assert parsed is None, f"{case['name']}: expected no allowlisted parser"
            continue
        assert parsed is not None, f"{case['name']}: expected a parser match"
        assert parsed.parser_version == "1", case["name"]
        assert parsed.kind == expected["kind"], case["name"]
        assert parsed.amount_minor == expected["amount_minor"], case["name"]
        assert parsed.account_last4 == expected["account_last4"], case["name"]
        assert parsed.merchant == expected["merchant"], case["name"]
        assert parsed.reference_id == expected["reference_id"], case["name"]
        assert parsed.trusted == expected["trusted"], case["name"]
        occurred_on = parsed.occurred_on.isoformat() if parsed.occurred_on else None
        assert occurred_on == expected["occurred_on"], case["name"]
        assert pipeline.DIRECTIONS.get(parsed.kind) == expected["direction"], case["name"]

    # The one-time history-import contract: stage_only is per-item and defaults
    # to false for every live case. Imported history uses the same confidence
    # gate as live capture — high confidence books, low confidence stages with a
    # provenance note.
    import_cases = [case for case in contract["cases"] if case.get("stage_only")]
    assert [case["name"] for case in import_cases] == [
        "sms_history_import_books",
        "sms_history_import_low_confidence",
    ]
    for case in import_cases:
        assert case["source"] == "sms", case["name"]
        assert case["expect"]["ingest"]["status"] in {"auto_posted", "staged"}, case["name"]
    assert import_cases[1]["expect"]["ingest"]["note"].startswith(pipeline.IMPORT_REVIEW_NOTE)
    for case in contract["cases"]:
        if case not in import_cases:
            assert case.get("stage_only", False) is False, case["name"]


# --- Auth ---------------------------------------------------------------------


async def test_ingest_requires_a_paired_device(client, db, auth):
    _headers, user_id = auth
    unauthenticated = await client.post(INGEST_URL, json=_batch())
    assert unauthenticated.status_code in (401, 403), unauthenticated.text

    malformed = await client.post(
        INGEST_URL,
        json=_batch(),
        headers={"Authorization": "Bearer not-a-device-token"},
    )
    assert malformed.status_code == 401, malformed.text

    revoked_headers = await _pair_device(db, user_id)
    device = (
        await db.execute(select(WellbeingDevice).where(WellbeingDevice.user_id == user_id))
    ).scalar_one()
    device.revoked_at = datetime.now(UTC).replace(tzinfo=None)
    await db.flush()
    revoked = await client.post(INGEST_URL, json=_batch(), headers=revoked_headers)
    assert revoked.status_code == 401, revoked.text


async def test_ingest_rejects_bad_batches(client, db, auth):
    _headers, user_id = auth
    headers = await _pair_device(db, user_id)

    empty = await client.post(
        INGEST_URL,
        json={"batch_version": 1, "source": "phone", "items": []},
        headers=headers,
    )
    assert empty.status_code == 422, empty.text

    too_many = await client.post(
        INGEST_URL,
        json=_batch(items=[_item(external_id=f"item-{index}") for index in range(26)]),
        headers=headers,
    )
    assert too_many.status_code == 422, too_many.text

    oversized_body = await client.post(
        INGEST_URL,
        json=_batch(items=[_item(body="x" * 2001)]),
        headers=headers,
    )
    assert oversized_body.status_code == 422, oversized_body.text

    unknown_source = await client.post(
        INGEST_URL,
        json=_batch(source="email"),
        headers=headers,
    )
    assert unknown_source.status_code == 422, unknown_source.text


# --- Evidence and staging -----------------------------------------------------


async def test_phone_notification_stages_evidence_for_review(client, db, auth):
    headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    device_headers = await _pair_device(db, user_id)
    item = _item()

    response = await client.post(INGEST_URL, json=_batch(items=[item]), headers=device_headers)
    assert response.status_code == 202, response.text
    assert response.json() == {
        "accepted": 1,
        "duplicates": 0,
        "staged": 1,
        "posted": 0,
        "merged": 0,
        "ignored": 0,
        "parse_failed": 0,
        "failed": 0,
    }

    source = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.source == "phone",
            )
        )
    ).scalar_one()
    assert source.external_message_id == item["external_id"]
    assert source.sender == "com.google.android.apps.nbu.paisa.user"
    assert source.subject == "Payment successful"
    # Raw evidence is encrypted at rest but recoverable for a re-parse/audit.
    assert decrypt_body(source.raw_body_encrypted or b"") == item["body"]
    assert item["body"].encode() not in (source.raw_body_encrypted or b"")

    review = await client.get("/api/finance/review", headers=headers)
    assert review.status_code == 200, review.text
    rows = review.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "phone"
    assert row["status"] == "staged"
    assert row["amount_minor"] == 25_000
    assert row["merchant"] == "Swiggy"
    assert row["sender"] == "com.google.android.apps.nbu.paisa.user"
    assert row["note"], "a staged phone capture explains why it needs review"

    accepted = await client.post(
        f"/api/finance/review/{row['id']}/accept",
        headers=headers,
        json={"head": "Dining"},
    )
    assert accepted.status_code == 200, accepted.text
    payload = accepted.json()
    assert payload["transaction"]["source"] == "phone"
    assert payload["transaction"]["amount_minor"] == 25_000
    assert payload["transaction"]["head_name"] == "Dining"


async def test_device_ingest_is_idempotent_per_external_id(client, db, auth):
    _headers, user_id = auth
    device_headers = await _pair_device(db, user_id)
    first = await client.post(INGEST_URL, json=_batch(), headers=device_headers)
    assert first.status_code == 202, first.text

    replay = await client.post(INGEST_URL, json=_batch(), headers=device_headers)
    assert replay.status_code == 202, replay.text
    assert replay.json()["duplicates"] == 1
    assert replay.json()["accepted"] == 0

    # The external id is the identity: a re-sent item with changed text must not
    # create a second source record/candidate (the phone retries a queued item).
    changed = await client.post(
        INGEST_URL,
        json=_batch(items=[_item(body="₹999 paid to Zepto.")]),
        headers=device_headers,
    )
    assert changed.json()["duplicates"] == 1
    count = await db.scalar(
        select(func.count())
        .select_from(FinanceSourceRecord)
        .where(FinanceSourceRecord.user_id == user_id)
    )
    assert count == 1
    candidates = await db.scalar(
        select(func.count())
        .select_from(FinanceCaptureCandidate)
        .where(FinanceCaptureCandidate.user_id == user_id)
    )
    assert candidates == 1


# --- Booking and classification ----------------------------------------------


async def test_complete_bank_sms_autobooks_once(client, db, auth):
    _headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "HDFC Savings", "kind": "bank", "last4": "1234"}
    )
    device_headers = await _pair_device(db, user_id)
    contract = fixtures.load_device_contract()
    sms_case = next(case for case in contract["cases"] if case["name"] == "sms_bank_debit")
    item = _item(
        external_id="sms-item-1",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
    )

    response = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[item]), headers=device_headers
    )
    assert response.status_code == 202, response.text
    report = response.json()
    assert report["posted"] == 1, report
    assert report["staged"] == 0

    transaction = (
        await db.execute(select(FinanceTransaction).where(FinanceTransaction.user_id == user_id))
    ).scalar_one()
    assert transaction.source == "sms"
    assert transaction.external_ref == "sms-item-1"
    assert transaction.direction == "expense"
    assert transaction.amount_minor == 200_000
    assert transaction.occurred_on.isoformat() == "2026-10-31"

    replay = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[item]), headers=device_headers
    )
    assert replay.json()["duplicates"] == 1
    transaction_count = await db.scalar(
        select(func.count())
        .select_from(FinanceTransaction)
        .where(FinanceTransaction.user_id == user_id)
    )
    assert transaction_count == 1

    cursor = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == user_id,
                FinanceImportCursor.source == "sms",
            )
        )
    ).scalar_one()
    assert cursor.watermark == str(item["posted_at_ms"])
    assert cursor.last_synced_at is not None


async def test_high_confidence_history_import_books(client, db, auth):
    headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "HDFC Savings", "kind": "bank", "last4": "1234"}
    )
    device_headers = await _pair_device(db, user_id)
    contract = fixtures.load_device_contract()
    sms_case = next(
        case for case in contract["cases"] if case["name"] == "sms_history_import_books"
    )
    item = _item(
        external_id="import-sms-1",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
        stage_only=True,
    )

    response = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[item]), headers=device_headers
    )
    assert response.status_code == 202, response.text
    report = response.json()
    assert report["posted"] == 1, report
    assert report["staged"] == 0, report

    transaction = (
        await db.execute(select(FinanceTransaction).where(FinanceTransaction.user_id == user_id))
    ).scalar_one()
    assert transaction.source == "sms"
    assert transaction.direction == "expense"
    assert transaction.amount_minor == 200_000
    review = await client.get("/api/finance/review", headers=headers)
    assert review.json() == []


async def test_low_confidence_history_import_stages_with_provenance(client, db, auth):
    headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    device_headers = await _pair_device(db, user_id)
    contract = fixtures.load_device_contract()
    sms_case = next(
        case for case in contract["cases"] if case["name"] == "sms_history_import_low_confidence"
    )
    item = _item(
        external_id="import-sms-low-1",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
        stage_only=True,
    )

    response = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[item]), headers=device_headers
    )
    assert response.status_code == 202, response.text
    report = response.json()
    assert report["staged"] == 1, report
    assert report["posted"] == 0, report
    transaction_count = await db.scalar(
        select(func.count())
        .select_from(FinanceTransaction)
        .where(FinanceTransaction.user_id == user_id)
    )
    assert transaction_count == 0

    expected_note = sms_case["expect"]["ingest"]["note"]
    candidate = (
        await db.execute(
            select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
        )
    ).scalar_one()
    assert candidate.status == "staged"
    assert candidate.note == expected_note
    assert candidate.note.startswith(pipeline.IMPORT_REVIEW_NOTE)

    review = await client.get("/api/finance/review", headers=headers)
    assert review.status_code == 200, review.text
    rows = review.json()
    assert [row["id"] for row in rows] == [candidate.id]
    assert rows[0]["note"] == expected_note


async def test_stage_only_strong_duplicate_still_merges(client, db, auth):
    _headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "HDFC Savings", "kind": "bank", "last4": "1234"}
    )
    device_headers = await _pair_device(db, user_id)
    contract = fixtures.load_device_contract()
    sms_case = next(case for case in contract["cases"] if case["name"] == "sms_bank_debit")
    live_item = _item(
        external_id="live-sms-1",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
    )
    await client.post(
        INGEST_URL, json=_batch(source="sms", items=[live_item]), headers=device_headers
    )
    backfill_item = _item(
        external_id="backfill-strong-dup-1",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
        stage_only=True,
    )

    response = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[backfill_item]), headers=device_headers
    )

    assert response.status_code == 202, response.text
    report = response.json()
    assert report["merged"] == 1, report
    assert report["staged"] == 0, report
    transaction_count = await db.scalar(
        select(func.count())
        .select_from(FinanceTransaction)
        .where(FinanceTransaction.user_id == user_id)
    )
    assert transaction_count == 1


@pytest.mark.parametrize(
    ("name", "expected_report_key", "expected_transaction_direction"),
    [
        ("otp_never_uploaded", "ignored", None),
        ("failed_payment_never_uploaded", "ignored", None),
        ("payment_request_never_uploaded", "ignored", None),
        ("promo_never_uploaded", "ignored", None),
        ("sms_statement_summary_ignored", "ignored", None),
        ("card_bill_payment_is_transfer", "posted", "transfer"),
        ("sms_imps_transfer", "posted", "transfer"),
        ("sms_atm_withdrawal_transfer", "posted", "transfer"),
        ("sms_utkarsh_by_trf_transfer", "posted", "transfer"),
        ("sms_reversal_is_refund", "posted", "refund"),
        ("sms_fd_interest_is_income", "posted", "income"),
        ("sms_overseas_remittance_debit_stages", "staged", None),
    ],
)
async def test_non_spend_captures_never_book_as_spending(
    client, db, auth, name, expected_report_key, expected_transaction_direction
):
    _headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "Infinia", "kind": "credit_card", "last4": "2210"}
    )
    device_headers = await _pair_device(db, user_id)
    case = next(case for case in fixtures.load_device_contract()["cases"] if case["name"] == name)
    item = _item(
        external_id=f"case-{name}",
        sender=case["sender"],
        title=case["title"],
        body=case["body"],
    )
    response = await client.post(
        INGEST_URL,
        json=_batch(source=case["source"], items=[item]),
        headers=device_headers,
    )
    assert response.status_code == 202, response.text
    report = response.json()
    assert report[expected_report_key] == 1, (name, report)

    transactions = list(
        (
            await db.execute(
                select(FinanceTransaction).where(FinanceTransaction.user_id == user_id)
            )
        ).scalars()
    )
    if expected_transaction_direction is None:
        assert transactions == [], f"{name} must never create a ledger row"
    else:
        assert len(transactions) == 1
        assert transactions[0].direction == expected_transaction_direction

    if expected_report_key == "ignored":
        # Evidence-only: the source record exists for a later parser version, but
        # there is no candidate in the review queue.
        source = (
            await db.execute(
                select(FinanceSourceRecord).where(
                    FinanceSourceRecord.user_id == user_id,
                    FinanceSourceRecord.external_message_id == f"case-{name}",
                )
            )
        ).scalar_one()
        candidate = await db.scalar(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.source_record_id == source.id
            )
        )
        assert candidate is None


async def test_transfer_never_counts_in_spending_reads(client, db, auth):
    headers, user_id = auth
    await finance_service.list_heads(db, user_id)
    await finance_service.create_account(
        db, user_id, {"name": "Infinia", "kind": "credit_card", "last4": "2210"}
    )
    device_headers = await _pair_device(db, user_id)
    case = next(
        case
        for case in fixtures.load_device_contract()["cases"]
        if case["name"] == "card_bill_payment_is_transfer"
    )
    item = _item(
        external_id="transfer-item-1",
        sender=case["sender"],
        title=case["title"],
        body=case["body"],
    )
    response = await client.post(INGEST_URL, json=_batch(items=[item]), headers=device_headers)
    assert response.status_code == 202, response.text

    transactions = await client.get("/api/finance/transactions", headers=headers)
    payload = transactions.json()
    assert payload["count"] == 1
    assert payload["transactions"][0]["direction"] == "transfer"
    assert payload["transactions"][0]["source"] == "phone"
    # Net spend excludes transfers, so a card-bill payment never inflates Money.
    assert payload["total_minor"] == 0


async def test_device_capture_is_owner_scoped(client, db, auth, sample_user):
    """A device token writes evidence for its own owner only, and review is scoped."""
    headers, user_id = auth
    other_response = await client.post(
        "/api/auth/register",
        json={"email": "other-device@example.com", "password": PASSWORD, "name": "Other"},
    )
    assert other_response.status_code == 200, other_response.text
    other_body = other_response.json()
    other_headers = {"Authorization": f"Bearer {other_body['token']}"}
    other_user_id = other_body["user"]["id"]

    device_headers = await _pair_device(db, user_id)
    other_device = await _pair_device(db, other_user_id, name="Other Pixel")

    first = await client.post(INGEST_URL, json=_batch(), headers=device_headers)
    assert first.status_code == 202, first.text
    second_item = _item(external_id="other-item-1", body="You paid ₹90.00 to Chai Point.")
    second = await client.post(INGEST_URL, json=_batch(items=[second_item]), headers=other_device)
    assert second.status_code == 202, second.text

    mine = (
        (
            await db.execute(
                select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    theirs = (
        (
            await db.execute(
                select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == other_user_id)
            )
        )
        .scalars()
        .all()
    )
    assert [row.external_message_id for row in mine] == ["device-item-1"]
    assert [row.external_message_id for row in theirs] == ["other-item-1"]
    assert len((await client.get("/api/finance/review", headers=headers)).json()) == 1
    assert len((await client.get("/api/finance/review", headers=other_headers)).json()) == 1


async def test_batch_source_and_item_counts_are_split_by_source(client, db, auth):
    _headers, user_id = auth
    device_headers = await _pair_device(db, user_id)
    phone = _item()
    sms_case = next(
        case
        for case in fixtures.load_device_contract()["cases"]
        if case["name"] == "sms_bank_debit"
    )
    sms = _item(
        external_id="sms-item-2",
        sender=sms_case["sender"],
        title=sms_case["title"],
        body=sms_case["body"],
    )
    phone_response = await client.post(
        INGEST_URL, json=_batch(items=[phone]), headers=device_headers
    )
    sms_response = await client.post(
        INGEST_URL, json=_batch(source="sms", items=[sms]), headers=device_headers
    )
    assert phone_response.json()["accepted"] == 1
    assert sms_response.json()["accepted"] == 1
    sources = set(
        (
            await db.execute(
                select(FinanceSourceRecord.source).where(FinanceSourceRecord.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    assert sources == {"phone", "sms"}
