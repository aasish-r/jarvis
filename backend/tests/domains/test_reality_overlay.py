from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent
from app.domains.wellbeing.service import planner_day_wellbeing

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "reality@example.com",
            "password": _TEST_PASSWORD,
            "name": "Reality User",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
def mock_gcal_empty(monkeypatch):
    async def _mock(db, user_id, d):
        return []

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _mock)


async def _seed_device(db, user_id: str) -> WellbeingDevice:
    device = WellbeingDevice(user_id=user_id, name="mac", token_hash="x")
    db.add(device)
    await db.flush()
    return device


async def _seed_event(
    db,
    user_id: str,
    device_id: str,
    *,
    occurred_at: datetime,
    domain: str | None = "slack.com",
    app_package: str | None = None,
    event_type: str = "tab_focused",
    platform: str = "web",
) -> None:
    db.add(
        WellbeingEvent(
            user_id=user_id,
            device_id=device_id,
            event_type=event_type,
            domain=domain,
            platform=platform,
            app_package=app_package,
            occurred_at=occurred_at,
        )
    )


async def _seed_block(
    db,
    user_id: str,
    *,
    start: datetime,
    end: datetime,
    block_type: str = "focus",
) -> TimeBlock:
    block = TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type=block_type,
        source="manual",
        starts_at=start,
        ends_at=end,
        status="planned",
    )
    db.add(block)
    await db.flush()
    return block


@pytest.mark.asyncio
async def test_overlay_returns_per_open_records(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 11, 0, 0)
    block = await _seed_block(db, sample_user.id, start=start, end=end)

    await _seed_event(db, sample_user.id, device.id, occurred_at=start + timedelta(minutes=10))
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=10, seconds=30),
        event_type="tab_blurred",
    )
    await _seed_event(db, sample_user.id, device.id, occurred_at=start + timedelta(minutes=30))
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=31),
        event_type="tab_blurred",
    )

    overlay = await get_reality_overlay(db, sample_user.id, start.date())

    assert str(block.id) in overlay
    reality = overlay[str(block.id)]
    assert len(reality["opens"]) == 2
    assert reality["total_opens"] == 2
    assert all(
        {"at", "label", "duration_seconds", "big"} <= set(open_record)
        for open_record in reality["opens"]
    )


@pytest.mark.asyncio
async def test_overlay_classifies_small_vs_big_at_5min_threshold(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 11, 0, 0)
    block = await _seed_block(db, sample_user.id, start=start, end=end)

    await _seed_event(db, sample_user.id, device.id, occurred_at=start + timedelta(minutes=10))
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=11),
        event_type="tab_blurred",
    )
    await _seed_event(db, sample_user.id, device.id, occurred_at=start + timedelta(minutes=40))
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=46),
        event_type="tab_blurred",
    )

    overlay = await get_reality_overlay(db, sample_user.id, start.date())

    reality = overlay[str(block.id)]
    assert reality["small_count"] == 1
    assert reality["big_count"] == 1
    assert reality["small_count"] + reality["big_count"] == reality["total_opens"]
    assert reality["small_seconds"] + reality["big_seconds"] == reality["total_lost_seconds"]


@pytest.mark.asyncio
async def test_overlay_returns_empty_for_no_blocks(db, sample_user):
    overlay = await get_reality_overlay(db, sample_user.id, datetime(2026, 7, 3).date())
    assert overlay == {}


@pytest.mark.asyncio
async def test_overlay_skips_meeting_blocks(db, sample_user):
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 10, 0, 0)
    await _seed_block(db, sample_user.id, start=start, end=end, block_type="meeting")

    overlay = await get_reality_overlay(db, sample_user.id, start.date())

    assert overlay == {}


@pytest.mark.asyncio
async def test_overlay_with_zero_opens_returns_zero_totals(db, sample_user):
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 10, 0, 0)
    block = await _seed_block(db, sample_user.id, start=start, end=end)

    overlay = await get_reality_overlay(db, sample_user.id, start.date())

    reality = overlay[str(block.id)]
    assert reality["opens"] == []
    assert reality["total_lost_seconds"] == 0
    assert reality["total_opens"] == 0
    assert reality["planned_seconds"] == 3600
    assert reality["focused_seconds"] == 3600


@pytest.mark.asyncio
async def test_overlay_label_prefers_domain_over_package(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    block = await _seed_block(db, sample_user.id, start=start, end=start + timedelta(hours=1))

    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=5),
        domain="instagram.com",
        app_package="com.instagram.android",
    )
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=6),
        domain="instagram.com",
        app_package="com.instagram.android",
        event_type="tab_blurred",
    )

    overlay = await get_reality_overlay(db, sample_user.id, start.date())

    assert overlay[str(block.id)]["opens"][0]["label"] == "instagram.com"


@pytest.mark.asyncio
async def test_day_read_attaches_reality_to_focus_block(client, auth_and_user, mock_gcal_empty):
    headers, _ = auth_and_user
    start = datetime(2026, 7, 3, 9, 0, 0)

    create = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Deep work",
            "block_type": "focus",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=2)).isoformat(),
            "source": "manual",
        },
    )
    assert create.status_code == 200, create.text

    response = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    assert response.status_code == 200, response.text

    blocks = response.json()["scheduled_blocks"]
    focus_blocks = [block for block in blocks if block["block_type"] == "focus"]
    assert focus_blocks
    assert "reality" in focus_blocks[0]
    assert focus_blocks[0]["reality"] is None


@pytest.mark.asyncio
async def test_day_read_reality_null_for_meeting_block(client, auth_and_user, mock_gcal_empty):
    headers, _ = auth_and_user
    start = datetime(2026, 7, 3, 9, 0, 0)

    create = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Break",
            "block_type": "meeting",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(minutes=30)).isoformat(),
            "source": "manual",
        },
    )
    assert create.status_code == 200, create.text

    response = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    assert response.status_code == 200, response.text

    blocks = response.json()["scheduled_blocks"]
    meeting_block = next(block for block in blocks if block["block_type"] == "meeting")
    assert meeting_block["reality"] is None


@pytest.mark.asyncio
async def test_planner_day_wellbeing_returns_segments_and_totals(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 10, 0, 0)
    await _seed_event(db, sample_user.id, device.id, occurred_at=start, domain="x.com")
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=7),
        domain="x.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(db, sample_user.id, start.date())

    assert payload["totals"]["lost_minutes"] == 7
    assert payload["totals"]["opens"] == 1
    assert payload["segments"][0]["label"] == "x.com"
    assert payload["segments"][0]["active_minutes"] == 7


@pytest.mark.asyncio
async def test_planner_day_wellbeing_splits_repeated_sessions(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 10, 0, 0)
    await _seed_event(db, sample_user.id, device.id, occurred_at=start, domain="x.com")
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=7),
        domain="x.com",
        event_type="tab_blurred",
    )
    second_start = datetime(2026, 7, 4, 16, 0, 0)
    await _seed_event(db, sample_user.id, device.id, occurred_at=second_start, domain="x.com")
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=second_start + timedelta(minutes=5),
        domain="x.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(db, sample_user.id, start.date())

    assert len(payload["segments"]) == 2
    assert payload["segments"][0]["start"] < payload["segments"][1]["start"]
    assert payload["segments"][0]["label"] == "x.com"
    assert payload["segments"][1]["label"] == "x.com"
    assert payload["totals"]["opens"] == 2


@pytest.mark.asyncio
async def test_planner_day_wellbeing_marks_focus_overlap_and_merges_youtube(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 11, 0, 0)
    focus_window = [(start, start + timedelta(minutes=30))]
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=2),
        domain="youtube.com",
    )
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=8),
        domain="youtube.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(
        db,
        sample_user.id,
        start.date(),
        focus_blocks=focus_window,
    )

    assert payload["segments"][0]["overlaps_planned_focus"] is True
    assert payload["top_distractions"][0]["domain"] == "youtube.com"


@pytest.mark.asyncio
async def test_planner_day_wellbeing_canonicalizes_android_youtube_label(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 11, 0, 0)
    focus_window = [(start, start + timedelta(minutes=30))]
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=2),
        domain=None,
        app_package="com.google.android.youtube",
        platform="android",
    )
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=8),
        domain=None,
        app_package="com.google.android.youtube",
        platform="android",
        event_type="app_blurred",
    )

    payload = await planner_day_wellbeing(
        db,
        sample_user.id,
        start.date(),
        focus_blocks=focus_window,
    )

    assert payload["segments"][0]["label"] == "YouTube"
    assert payload["focus_block_compliance"][0]["top_domain"] == "YouTube"


@pytest.mark.asyncio
async def test_planner_day_wellbeing_future_day_returns_empty_totals(db, sample_user):
    payload = await planner_day_wellbeing(db, sample_user.id, datetime(2026, 7, 5).date())

    assert payload["totals"]["lost_minutes"] == 0
    assert payload["totals"]["opens"] == 0
    assert payload["segments"] == []
    assert payload["top_distractions"] == []
    assert payload["focus_block_compliance"] == []


@pytest.mark.asyncio
async def test_planner_day_wellbeing_uses_local_day_bounds(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 0, 10, tzinfo=ZoneInfo("Asia/Kolkata"))
    await _seed_event(db, sample_user.id, device.id, occurred_at=start, domain="x.com")
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=6),
        domain="x.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(db, sample_user.id, datetime(2026, 7, 4).date())

    assert payload["totals"]["opens"] == 1
    assert payload["segments"][0]["label"] == "x.com"
