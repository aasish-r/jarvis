import json
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.guidelines.models import Guideline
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


async def test_create_focus_session(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "focus",
            "duration_minutes": 45,
            "flow_state": True,
        },
    )
    assert res.status_code == 200
    assert res.json()["flow_state"] is True


async def test_create_mental_log_declares_mental_effect(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "session_type": "focus"},
    )
    assert res.status_code == 200, res.text
    assert res.headers.get("x-data-effects") == "mental"


async def test_create_meditation(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "meditation",
            "duration_minutes": 15,
        },
    )
    assert res.json()["session_type"] == "meditation"


async def test_create_mood_entry(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "mood",
            "mood_score": 7,
            "energy_level": 8,
        },
    )
    assert res.json()["mood_score"] == 7


async def test_list_mental(client, auth_headers):
    await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "session_type": "focus"},
    )
    res = await client.get("/api/mental/logs", headers=auth_headers)
    assert len(res.json()) == 1


async def test_update_mental(client, auth_headers):
    c = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "session_type": "focus"},
    )
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/mental/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_mental_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/mental/logs", headers=h1, json={"date": "2026-04-29", "session_type": "focus"}
    )
    await client.post(
        "/api/mental/logs", headers=h2, json={"date": "2026-04-29", "session_type": "focus"}
    )
    assert len((await client.get("/api/mental/logs", headers=h1)).json()) == 1
    assert len((await client.get("/api/mental/logs", headers=h2)).json()) == 1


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


async def test_focus_overview_uses_highest_applicable_target_and_evidence(client, auth_headers, db):
    user = (await db.execute(select(User).where(User.email == "u@e.com"))).scalar_one()
    db.add_all(
        [
            Guideline(
                user_id=user.id,
                kind="generic",
                params={"text": "Focus for 2 hours a day"},
                dow_mask="M------",
            ),
            Guideline(
                user_id=user.id,
                kind="generic",
                params={"text": "4h of deep work daily"},
                dow_mask="M------",
            ),
            Guideline(
                user_id=user.id,
                kind="generic",
                params={"text": "Focus for 8 hours a day"},
                dow_mask="M------",
                status="archived",
            ),
            Guideline(
                user_id=user.id,
                kind="generic",
                params={"text": "Take breaks"},
                dow_mask="M------",
            ),
        ]
    )
    await db.flush()

    summary = await mental_service.get_focus_summary(db, user.id, date(2026, 7, 27))
    target, evidence = await mental_service.list_focus_guideline_evidence(
        db, user.id, date(2026, 7, 27), summary["today_focus_minutes"]
    )

    assert summary["required_focus_minutes"] == 240
    assert target == 240
    assert {item["status"] for item in evidence} == {"behind", "awaiting_evidence"}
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


async def test_journal_completed_statement_completes_matching_habit(client, auth_headers):
    habits = (await client.get("/api/mental/focus-habits", headers=auth_headers)).json()
    meditation = next(h for h in habits if h["title"] == "10m meditation")
    await client.put(
        f"/api/mental/focus-habits/{meditation['id']}",
        headers=auth_headers,
        json={"match_keywords": ["meditated"]},
    )
    await client.put(
        "/api/journal/2026-06-27",
        headers=auth_headers,
        json={"text": "I meditated today and felt calmer."},
    )

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": True,
            "has_events": False,
        }
    )
    extract_json = json.dumps({"items": []})

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-06-27/extract", headers=auth_headers)

    assert res.status_code == 200
    dashboard = await client.get(
        "/api/mental/focus-dashboard?date=2026-06-27",
        headers=auth_headers,
    )
    habit = next(h for h in dashboard.json()["habits"] if h["id"] == meditation["id"])
    assert habit["done"] is True
    assert habit["source"] == "journal"
    assert habit["evidence"] == "I meditated today"
