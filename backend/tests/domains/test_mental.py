from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.memory.models import Memory
from app.domains.mental import service as mental_service
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingDailyRollup, WellbeingDevice, WellbeingEvent


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_mental_log_crud_is_gone(client, auth_headers):
    """#550 removed mood logging: the log endpoints no longer exist."""
    res = await client.get("/api/mental/logs", headers=auth_headers)
    assert res.status_code in {404, 405}


async def test_focus_habits_seed_defaults_on_first_read(client, auth_headers):
    res = await client.get("/api/mental/focus-habits", headers=auth_headers)

    assert res.status_code == 200
    assert [h["title"] for h in res.json()] == [
        "Phone away",
        "10m meditation",
        "Site blocker on",
    ]
    assert all(h["active"] for h in res.json())


async def test_focus_habit_completion_upserts_one_row_per_day(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    habit_id = habits[0]["id"]

    first = await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )
    second = await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    done = [h for h in dashboard.json()["habits"] if h["id"] == habit_id]
    assert len(done) == 1
    assert done[0]["done"] is True
    assert done[0]["source"] == "manual"


async def test_focus_habit_delete_completion_unticks_auto_or_manual(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    habit_id = habits[0]["id"]
    await client.put(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    res = await client.delete(
        f"/api/mental/focus-habits/{habit_id}/completion?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    habit = next(h for h in dashboard.json()["habits"] if h["id"] == habit_id)
    assert habit["done"] is False
    assert habit["source"] is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Focus for 4 hours a day", 240),
        ("Focus for 4 hours on work", 240),
        ("4h of deep work daily", 240),
        ("Do 120 minutes focused work per day", 120),
        ("Be more focused", None),
        ("Exercise for 45 minutes daily", None),
    ],
)
def test_parse_daily_focus_target(text, expected):
    assert mental_service.parse_daily_focus_target(text) == expected


def _rule(user_id, text, *, weekdays=None, status="active", kind="rule", domain="planning"):
    return Memory(
        user_id=user_id,
        text=text,
        category="schedule",
        domain=domain,
        kind=kind,
        status=status,
        schedule={"weekdays": weekdays} if weekdays is not None else None,
    )


async def test_focus_overview_uses_highest_applicable_target_and_evidence(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add_all(
        [
            _rule(user.id, "Focus for 2 hours a day", weekdays=[0]),
            _rule(user.id, "4h of deep work daily", weekdays=[0]),
            _rule(user.id, "Focus for 8 hours a day", weekdays=[0], status="forgotten"),
            _rule(user.id, "Take breaks", weekdays=[0]),
            _rule(user.id, "Focus for 9 hours a day", weekdays=[0], kind="fact"),
            # A Money or Health rule never sets a focus target or shows as evidence.
            _rule(user.id, "Focus 10 hours a day on spending", weekdays=[0], domain="money"),
            _rule(user.id, "No coffee after 4", weekdays=[0], domain="health"),
        ]
    )
    await db.flush()

    summary = await mental_service.get_focus_summary(db, user.id, date(2026, 7, 27))
    target, evidence = await mental_service.list_focus_rule_evidence(
        db, user.id, date(2026, 7, 27), summary["today_focus_minutes"]
    )

    assert summary["required_focus_minutes"] == 240
    assert target == 240
    assert {item["status"] for item in evidence} == {"behind", "awaiting_evidence"}
    assert not {"Focus 10 hours a day on spending", "No coffee after 4"} & {
        item["text"] for item in evidence
    }
    assert (
        next(item for item in evidence if item["text"] == "4h of deep work daily")["detail"]
        == "240m remaining"
    )


async def test_focus_dashboard_correlates_planner_blocks_with_wellbeing(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    await client.post(
        "/api/planner/slots",
        headers=auth_headers,
        json={
            "title": "Deep work: Planner polish",
            "block_type": "focus",
            "starts_at": "2026-06-27T09:00:00+00:00",
            "ends_at": "2026-06-27T10:30:00+00:00",
            "effort_category": "deep_work",
        },
    )
    device = WellbeingDevice(id="dev-1", user_id=user.id, name="Chrome", token_hash="x")
    db.add(device)
    db.add(
        WellbeingDailyRollup(
            user_id=user.id,
            date=date(2026, 6, 27),
            domain="x.com",
            platform="web",
            category="distracting",
            opens_count=7,
            active_seconds=19 * 60,
            scroll_burst_count=0,
        )
    )
    db.add_all(
        [
            WellbeingEvent(
                user_id=user.id,
                device_id="dev-1",
                event_type="tab_focused",
                domain="x.com",
                occurred_at=datetime.fromisoformat("2026-06-27T09:10:00+00:00"),
            ),
            WellbeingEvent(
                user_id=user.id,
                device_id="dev-1",
                event_type="tab_blurred",
                domain="x.com",
                occurred_at=datetime.fromisoformat("2026-06-27T09:29:00+00:00"),
            ),
        ]
    )
    await db.flush()

    res = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    body = res.json()
    assert body["stats"]["planned_focus_minutes"] == 90
    assert body["stats"]["slipped_minutes"] == 19
    assert body["blocks"][0]["title"] == "Deep work: Planner polish"
    assert body["blocks"][0]["focused_minutes"] == 71
    assert body["blocks"][0]["top_distraction"] == "x.com"
    assert body["top_distractions"][0]["label"] == "x.com"
    # Focus minutes come from focus blocks alone (planned minus distracted), and
    # the mood-derived quality score is gone (#550).
    assert body["stats"]["actual_focus_minutes"] == 71
    assert "quality_score" not in body["stats"]
    summary = await mental_service.get_focus_summary(db, user.id, date(2026, 6, 27))
    assert summary["today_focus_minutes"] == 71


async def test_focus_overview_separates_in_block_and_day_wide_distraction(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    await client.post(
        "/api/planner/slots",
        headers=auth_headers,
        json={
            "title": "Deep work",
            "block_type": "focus",
            "starts_at": "2026-07-28T09:00:00+00:00",
            "ends_at": "2026-07-28T10:00:00+00:00",
            "effort_category": "deep_work",
        },
    )
    device = WellbeingDevice(id="overview-device", user_id=user.id, name="Chrome", token_hash="x")
    db.add_all(
        [
            device,
            WellbeingDailyRollup(
                user_id=user.id,
                date=date(2026, 7, 28),
                domain="youtube.com",
                platform="web",
                category="entertainment",
                opens_count=21,
                active_seconds=31 * 60,
                scroll_burst_count=0,
            ),
            WellbeingEvent(
                user_id=user.id,
                device_id=device.id,
                event_type="tab_focused",
                domain="youtube.com",
                occurred_at=datetime.fromisoformat("2026-07-28T09:10:00+00:00"),
            ),
            WellbeingEvent(
                user_id=user.id,
                device_id=device.id,
                event_type="tab_blurred",
                domain="youtube.com",
                occurred_at=datetime.fromisoformat("2026-07-28T09:28:00+00:00"),
            ),
        ]
    )
    await db.flush()

    response = await client.get(
        "/api/mental/focus-overview?date=2026-07-28&weeks=2", headers=auth_headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["focus_summary"]["in_block_distraction_minutes"] == 18
    assert body["day_distractions"]["minutes"] == 31
    assert body["day_distractions"]["sources"] == [
        {"label": "YouTube", "opens": 21, "active_minutes": 31}
    ]
    assert body["focus_summary"]["blocks"][0]["status"] == "distracted"
    assert "top_distraction" not in body["focus_summary"]["blocks"][0]


async def test_focus_overview_has_no_history_fallback(client, auth_headers):
    response = await client.get("/api/mental/focus-overview?date=2026-07-28", headers=auth_headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert "coaching" not in body
    assert body["progress"]["has_history"] is False


async def test_focus_overview_progress_window_respects_weeks(client, auth_headers):
    response = await client.get(
        "/api/mental/focus-overview?date=2026-07-28&weeks=3", headers=auth_headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["progress"]["days"]) == 21


async def test_old_focus_coach_endpoint_is_retired(client, auth_headers):
    response = await client.get("/api/mental/focus-coach", headers=auth_headers)

    assert response.status_code == 404


async def test_focus_overview_tolerates_in_progress_session(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add(
        TimeBlock(
            user_id=user.id,
            title="Focus session",
            block_type="focus",
            source="manual",
            starts_at=datetime.fromisoformat("2026-07-28T09:00:00+00:00"),
            ends_at=None,
            status="in_progress",
        )
    )
    await db.flush()

    response = await client.get(
        "/api/mental/focus-overview?date=2026-07-28&weeks=2", headers=auth_headers
    )

    assert response.status_code == 200, response.text


async def test_focus_dashboard_labels_app_packages(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add(
        WellbeingDailyRollup(
            user_id=user.id,
            date=date(2026, 6, 27),
            domain=None,
            platform="android",
            app_package="com.instagram.android",
            category="distracting",
            opens_count=4,
            active_seconds=12 * 60,
            scroll_burst_count=0,
        )
    )
    await db.flush()

    res = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    assert res.json()["top_distractions"][0]["label"] == "Instagram"


async def test_focus_dashboard_merges_youtube_web_and_android(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add_all(
        [
            WellbeingDailyRollup(
                user_id=user.id,
                date=date(2026, 6, 27),
                domain="youtube.com",
                platform="web",
                app_package=None,
                category="entertainment",
                opens_count=2,
                active_seconds=5 * 60,
                scroll_burst_count=0,
            ),
            WellbeingDailyRollup(
                user_id=user.id,
                date=date(2026, 6, 27),
                domain=None,
                platform="android",
                app_package="com.google.android.youtube",
                category="entertainment",
                opens_count=3,
                active_seconds=12 * 60,
                scroll_burst_count=0,
            ),
        ]
    )
    await db.flush()

    res = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )

    assert res.status_code == 200
    top = res.json()["top_distractions"]
    assert len(top) == 1
    assert top[0]["label"] == "YouTube"
    assert top[0]["opens"] == 5
    assert top[0]["active_minutes"] == 17
    assert top[0]["context"] == "outside planned focus"


async def test_focus_habit_crud(client, auth_headers):
    created = await client.post(
        "/api/mental/focus-habits",
        headers=auth_headers,
        json={"title": "Walk outside", "match_keywords": ["walked outside"]},
    )
    assert created.status_code == 200
    habit_id = created.json()["id"]

    patched = await client.patch(
        f"/api/mental/focus-habits/{habit_id}",
        headers=auth_headers,
        json={"title": "Walk outdoors", "active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "Walk outdoors"
    assert patched.json()["active"] is False

    deleted = await client.delete(f"/api/mental/focus-habits/{habit_id}", headers=auth_headers)
    assert deleted.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    assert all(h["id"] != habit_id for h in dashboard.json()["habits"])


async def test_focus_target_follows_the_rule_weekdays(client, auth_headers, db):
    """AC11: "focus 4 hours a day" on Mon-Fri is 240 minutes on a weekday, absent on Saturday."""
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add_all(
        [
            _rule(user.id, "Focus 4 hours a day", weekdays=[0, 1, 2, 3, 4]),
            _rule(user.id, "Focus for 2 hours a day on any day", weekdays=None, kind="rule"),
        ]
    )
    await db.flush()

    monday = await mental_service.get_focus_summary(db, user.id, date(2026, 7, 27))
    saturday = await mental_service.get_focus_summary(db, user.id, date(2026, 8, 1))

    assert monday["required_focus_minutes"] == 240
    # Only the rule with no weekdays (every day) applies on Saturday.
    assert saturday["required_focus_minutes"] == 120
