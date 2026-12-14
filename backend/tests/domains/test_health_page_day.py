"""``GET /api/health/page/day``: everything logged on one day and its week (#581 T2).

AC1/AC5 (the data), AC4 (the dots) and AC11 (a shared viewer), through the route.
"""

from datetime import date, time, timedelta

from app.core.time import today as user_today
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.health.access import grant_active_health_access
from app.domains.health.models import HealthIssue, HealthOccurrence, MenstrualCycle
from app.domains.health_connect.models import HealthConnectDailyActivity
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _day(client, headers, day: date | None = None, **params) -> dict:
    if day is not None:
        params["day"] = day.isoformat()
    response = await client.get("/api/health/page/day", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _logged(body: dict) -> dict[str, bool]:
    return {p["date"]: p["logged"] for p in body["week"]}


def _meal(uid: str, day: date, kcal: float, protein: float, **extra) -> NutritionLog:
    return NutritionLog(
        user_id=uid,
        date=day,
        meal_type="lunch",
        description="meal",
        total_kcal=kcal,
        total_protein_g=protein,
        status="confirmed",
        **extra,
    )


def _issue(uid: str, name: str, **extra) -> HealthIssue:
    return HealthIssue(
        user_id=uid,
        display_name=name,
        normalized_name=name.casefold(),
        domain="physical",
        primary_category="pain",
        **extra,
    )


def _episode(uid: str, issue_id: str, start: date, end: date | None = None, severity: int = 4):
    return HealthOccurrence(
        user_id=uid,
        issue_id=issue_id,
        start_date=start,
        end_date=end,
        severity=severity,
        source_type="direct",
    )


async def test_empty_day_has_no_dots_and_no_kinds(client, db):
    headers, uid = await _register(client, "day-empty@example.com")
    body = await _day(client, headers)
    assert not any(_logged(body).values())
    assert body["kinds"] == []
    assert body["kcal"] is None and body["steps"] is None and body["weight_kg"] is None
    assert body["episodes"] == [] and body["cycle_line"] is None


async def test_everyday_totals_and_dots(client, db):
    headers, uid = await _register(client, "day-everyday@example.com")
    today = await user_today(db, uid)
    yesterday = today - timedelta(days=1)
    db.add_all(
        [
            _meal(uid, today, 600, 30),
            _meal(uid, today, 400, 20),
            _meal(uid, today, 0, 0, is_skipped=True),
            NutritionLog(
                user_id=uid,
                date=today,
                meal_type="dinner",
                description="pending",
                total_kcal=999,
                status="pending_review",
            ),
            WeightLog(user_id=uid, date=today, weight_kg=72.4, status="confirmed"),
            HealthConnectDailyActivity(user_id=uid, date=today, steps=8123),
            HealthConnectDailyActivity(user_id=uid, date=yesterday, steps=0),
            SleepLog(
                user_id=uid,
                date=yesterday,
                bed_time=time(23, 0),
                wake_time=time(6, 30),
                status="confirmed",
            ),
        ]
    )
    await db.flush()

    body = await _day(client, headers)
    assert body["kcal"] == 1000 and body["protein_g"] == 50
    assert body["steps"] == 8123
    assert body["weight_kg"] == 72.4
    assert set(body["kinds"]) == {"weight", "food", "sleep", "activity"}
    logged = _logged(body)
    assert logged[today.isoformat()] is True
    # Zero steps is not a logged day, but the night that ended that morning is.
    assert logged[yesterday.isoformat()] is True
    assert (await _day(client, headers, yesterday))["sleep_minutes"] == 450


async def test_a_workout_dots_its_day_but_a_steps_row_is_not_a_workout(client, db):
    headers, uid = await _register(client, "day-workout@example.com")
    today = await user_today(db, uid)
    d1, d2 = today - timedelta(days=1), today - timedelta(days=2)
    db.add_all(
        [
            PhysicalFitnessLog(
                user_id=uid,
                date=d1,
                log_type="workout",
                exercise_name="Run",
                duration_minutes=30,
                status="confirmed",
            ),
            PhysicalFitnessLog(
                user_id=uid, date=d2, log_type="steps", value=900, unit="steps", status="confirmed"
            ),
        ]
    )
    await db.flush()
    logged = _logged(await _day(client, headers))
    assert logged[d1.isoformat()] is True
    assert logged[d2.isoformat()] is False


async def test_episode_spanning_days_dots_each_and_skips_deleted_and_follows_merges(client, db):
    headers, uid = await _register(client, "day-episodes@example.com")
    today = await user_today(db, uid)
    survivor = _issue(uid, "Back pain")
    deleted = _issue(uid, "Gone", deleted_at=today)
    db.add_all([survivor, deleted])
    await db.flush()
    merged = _issue(uid, "Backache", merged_into_id=survivor.id)
    db.add(merged)
    await db.flush()
    db.add_all(
        [
            _episode(uid, survivor.id, today - timedelta(days=3), today - timedelta(days=1), 6),
            _episode(uid, merged.id, today, severity=3),
            _episode(uid, deleted.id, today - timedelta(days=5)),
        ]
    )
    await db.flush()

    body = await _day(client, headers)
    logged = _logged(body)
    for back in (3, 2, 1, 0):
        assert logged[(today - timedelta(days=back)).isoformat()] is True
    assert logged[(today - timedelta(days=5)).isoformat()] is False
    assert [(e["title"], e["severity"], e["card_key"]) for e in body["episodes"]] == [
        ("Back pain", 3, f"condition:{survivor.id}")
    ]

    middle = await _day(client, headers, today - timedelta(days=2))
    assert [(e["issue_id"], e["severity"]) for e in middle["episodes"]] == [(survivor.id, 6)]


async def test_picking_an_earlier_week_reads_that_week(client, db):
    headers, uid = await _register(client, "day-paging@example.com")
    today = await user_today(db, uid)
    old = today - timedelta(days=9)
    db.add(WeightLog(user_id=uid, date=old, weight_kg=75.0, status="confirmed"))
    await db.flush()

    this_week = await _day(client, headers)
    assert old.isoformat() not in _logged(this_week)
    earlier = await _day(client, headers, old)
    assert earlier["weight_kg"] == 75.0
    assert _logged(earlier)[old.isoformat()] is True
    assert len(earlier["week"]) == 7


async def _shared_setup(client, db, tag: str, period_role: str):
    _, owner_id = await _register(client, f"day-owner-{tag}@example.com")
    member_headers, member_id = await _register(client, f"day-member-{tag}@example.com")
    today = await user_today(db, owner_id)
    issue = _issue(owner_id, "Migraine")
    db.add(issue)
    await db.flush()
    db.add_all(
        [
            _episode(owner_id, issue.id, today - timedelta(days=1)),
            _meal(owner_id, today, 500, 25),
            WeightLog(user_id=owner_id, date=today, weight_kg=80, status="confirmed"),
            HealthConnectDailyActivity(user_id=owner_id, date=today, steps=5000),
            MenstrualCycle(
                user_id=owner_id,
                source_record_id=f"c-{tag}",
                start_date=today - timedelta(days=1),
                end_date=today,
            ),
        ]
    )
    await grant_active_health_access(db, owner_id, member_id, "viewer", period_role)
    await db.commit()
    body = await _day(client, member_headers, profile_user_id=owner_id)
    return today, body


async def test_shared_viewer_gets_only_episodes(client, db):
    today, body = await _shared_setup(client, db, "none", "none")
    assert body["kinds"] == []
    assert body["kcal"] is None and body["steps"] is None and body["weight_kg"] is None
    assert body["sleep_minutes"] is None
    assert body["cycle_line"] is None
    logged = _logged(body)
    assert logged[(today - timedelta(days=1)).isoformat()] is True
    # The owner's meal, steps and weight on today are not the viewer's to see.
    assert logged[today.isoformat()] is False


async def test_shared_viewer_with_period_access_gets_the_cycle_line(client, db):
    today, body = await _shared_setup(client, db, "period", "viewer")
    assert body["cycle_line"] == "Period · day 2"
    assert _logged(body)[today.isoformat()] is True
    assert body["kcal"] is None and body["kinds"] == []


async def test_future_day_is_rejected(client):
    headers, _ = await _register(client, "day-future@example.com")
    response = await client.get(
        "/api/health/page/day", headers=headers, params={"day": "2999-01-01"}
    )
    assert response.status_code == 422


async def test_an_open_period_runs_until_today(client, db):
    headers, uid = await _register(client, "day-open-period@example.com")
    today = await user_today(db, uid)
    db.add(
        MenstrualCycle(user_id=uid, source_record_id="open-1", start_date=today - timedelta(days=2))
    )
    await db.commit()

    yesterday = await _day(client, headers, today - timedelta(days=1))
    now = await _day(client, headers, today)

    assert yesterday["cycle_line"] == "Period · day 2"
    assert now["cycle_line"] == "Period · day 3"
    assert _logged(now)[today.isoformat()] is True


async def test_a_never_closed_old_period_does_not_fill_later_days(client, db):
    headers, uid = await _register(client, "day-stale-period@example.com")
    today = await user_today(db, uid)
    db.add(
        MenstrualCycle(
            user_id=uid, source_record_id="stale-1", start_date=today - timedelta(days=60)
        )
    )
    await db.commit()

    body = await _day(client, headers, today)

    assert body["cycle_line"] is None


async def test_sleep_in_a_past_week_is_read_from_that_week(client, db):
    headers, uid = await _register(client, "day-old-sleep@example.com")
    today = await user_today(db, uid)
    night = today - timedelta(days=40)
    db.add(
        SleepLog(
            user_id=uid,
            date=night,
            bed_time=time(23, 0),
            wake_time=time(6, 30),
            status="confirmed",
        )
    )
    await db.commit()

    body = await _day(client, headers, night)
    far = await _day(client, headers, today - timedelta(days=4000))

    assert body["sleep_minutes"] == 450
    assert _logged(body)[night.isoformat()] is True
    assert far["sleep_minutes"] is None
