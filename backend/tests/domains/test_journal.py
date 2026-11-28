"""Journal entry CRUD, staleness against the read snapshot, and write scheduling.

The Assistant's read of an entry is covered by ``test_journal_scheduling.py``,
``test_journal_backlog.py`` and ``test_journal_notes.py`` (the reader is mocked at its
interface there).
"""

import asyncio
from datetime import date

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_save_creates_entry(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["input_source_id"] is not None
    assert data["saved_at"] is not None


async def test_save_upserts_same_date(client, auth_headers):
    r1 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    r2 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Updated draft."},
    )
    assert r1.json()["input_source_id"] == r2.json()["input_source_id"]


async def test_get_entry(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Today was productive."},
    )
    res = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["text"] == "Today was productive."
    assert res.json()["date"] == "2026-05-01"
    assert res.json()["extraction_status"] == "pending"


async def test_get_entry_not_found(client, auth_headers):
    res = await client.get("/api/journal/2026-01-01", headers=auth_headers)
    assert res.status_code == 404


async def test_list_recent(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Day 1"},
    )
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Day 2"},
    )
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Day 3"},
    )
    res = await client.get("/api/journal/recent?days=2", headers=auth_headers)
    assert res.status_code == 200
    entries = res.json()
    assert len(entries) == 2
    assert entries[0]["date"] == "2026-05-03"
    assert entries[1]["date"] == "2026-05-02"


async def test_journal_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1 journal"})
    await client.put("/api/journal/2026-05-01", headers=h2, json={"text": "U2 journal"})

    e1 = await client.get("/api/journal/2026-05-01", headers=h1)
    e2 = await client.get("/api/journal/2026-05-01", headers=h2)
    assert e1.json()["text"] == "U1 journal"
    assert e2.json()["text"] == "U2 journal"


async def test_extract_without_entry_returns_404(client, auth_headers):
    res = await client.post("/api/journal/2026-01-01/extract", headers=auth_headers)
    assert res.status_code == 404


async def test_list_entry_dates(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Mon"})
    await client.put("/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wed"})
    await client.put("/api/journal/2026-05-02", headers=auth_headers, json={"text": "Fri"})

    res = await client.get(
        "/api/journal/dates?from_date=2026-04-28&to_date=2026-05-02",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == ["2026-04-28", "2026-04-30", "2026-05-02"]


async def test_list_entry_dates_empty_range(client, auth_headers):
    res = await client.get(
        "/api/journal/dates?from_date=2026-01-01&to_date=2026-01-07",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == []


async def test_list_entry_dates_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "dates1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "dates2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1"})
    await client.put("/api/journal/2026-05-02", headers=h2, json={"text": "U2"})

    res1 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h1
    )
    res2 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h2
    )
    assert res1.json()["dates"] == ["2026-05-01"]
    assert res2.json()["dates"] == ["2026-05-02"]


# ========================================================================
# Re-extract Dedup Tests (Task 5)
# ========================================================================


# ---- Delta extraction (#213) ----


# ---- Declared effects ----


async def test_save_declares_journal_effect(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "").split(",")
    assert "journal" in effects


# ---- Device-token write (ADR-0029, #146) ----


async def _pair_device(client, user_token: str) -> tuple[str, str]:
    """Return (raw_device_token, device_id) paired to the JWT's user."""
    headers = {"Authorization": f"Bearer {user_token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post("/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"})
    ).json()
    return exch["token"], exch["device_id"]


async def test_save_accepts_device_token(client):
    """The #138 Android fallback writes under a paired device token, not a JWT."""
    register = await client.post(
        "/api/auth/register",
        json={"email": "device@example.com", "password": "secret123", "name": "Device"},
    )
    device_token, _device_id = await _pair_device(client, register.json()["token"])

    res = await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_token}"},
        json={"text": "Captured from the phone without a login."},
    )

    assert res.status_code == 200, res.text
    assert res.json()["input_source_id"] is not None
    assert res.json()["saved_at"] is not None


async def test_device_token_write_is_scoped_to_the_device_user(client, auth_headers):
    """A device-token write lands on `device.user_id`, invisible to other users."""
    # auth_headers registers test@example.com; the device pairs to that same user.
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    device_token, _device_id = await _pair_device(client, token)

    await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_token}"},
        json={"text": "Written over the device token."},
    )

    # The owning user (JWT) sees the entry...
    owner = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert owner.status_code == 200
    assert owner.json()["text"] == "Written over the device token."

    # ...another user does not.
    other = await client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": "secret123", "name": "Other"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    assert (await client.get("/api/journal/2026-05-01", headers=other_headers)).status_code == 404


async def test_save_rejects_bad_device_token(client):
    register = await client.post(
        "/api/auth/register",
        json={"email": "badtoken@example.com", "password": "secret123", "name": "Bad"},
    )
    _device_token, device_id = await _pair_device(client, register.json()["token"])

    res = await client.put(
        "/api/journal/2026-05-01",
        headers={"Authorization": f"Bearer {device_id}.wrong"},
        json={"text": "Should not save."},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid token"


# --- #217: talk about an existing task's priority becomes a proposal ----------

# Triage that routes the entry to the task_action block, so the prompt carries
# the ACTIVE TASKS list the extraction can reference a task from.


# ---- append_entry service (backs the Assistant's journal.append Capability) ----


async def test_append_entry_joins_with_a_separator_and_creates_missing(db, sample_user):
    from app.domains.journal import service as journal_service

    entry_date = date(2026, 6, 1)

    created = await journal_service.append_entry(db, sample_user.id, entry_date, "First.")
    assert created.content == "First."

    extended = await journal_service.append_entry(db, sample_user.id, entry_date, "Second.")
    assert extended.id == created.id
    assert extended.content == "First.\n\n---\nSecond."


async def test_append_entry_marks_an_extracted_entry_stale(db, sample_user):
    from app.domains.journal import service as journal_service

    entry_date = date(2026, 6, 1)
    entry = await journal_service.append_entry(db, sample_user.id, entry_date, "First.")
    entry.extraction_status = "extracted"
    entry.extracted_content = entry.content
    await db.flush()

    updated = await journal_service.append_entry(db, sample_user.id, entry_date, "Second.")

    assert updated.extraction_status == "stale"


async def test_concurrent_upserts_converge_to_one_entry(db, sample_user):
    """Two racing writers converge on one row: same id, one row in the table."""
    from sqlalchemy import func, select

    from app.core.models import InputSource
    from app.domains.journal import service as journal_service
    from tests.conftest import test_session

    entry_date = date(2026, 6, 2)
    async with test_session() as db2:
        first, second = await asyncio.gather(
            journal_service.upsert_entry(db, sample_user.id, entry_date, "First writer."),
            journal_service.upsert_entry(db2, sample_user.id, entry_date, "Second writer."),
        )
        await db.flush()
        await db2.flush()

        assert first.id == second.id
        count = await db.scalar(
            select(func.count())
            .select_from(InputSource)
            .where(
                InputSource.user_id == sample_user.id,
                InputSource.type == "journal",
                InputSource.date == entry_date,
            )
        )

    assert count == 1


# --- reliability: an invented item type must not abort the entry ------------
