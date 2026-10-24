"""The shared coaching HTTP surface (#182/#191/#199).

Covers the reads and writes both clients use: the day review, the honest
plan-vs-actual, one disposition (with the reason rule), deferring a check-back,
and the phone's single Today read. The server owns every number; these tests pin
that contract rather than any presentation.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.time import day_bounds
from app.core.time import today as user_today
from app.domains.coaching import dispositions
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.review_models import CoachWeeklyReview
from app.domains.planner.models import TimeBlock
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.tasks.models import Task

TODAY = datetime.now(UTC).date()


@pytest.fixture(autouse=True)
async def _pin_today_to_the_user_local_day(db, sample_user):
    """Pin module-level ``TODAY`` to the user-local day the routes read.

    ``datetime.now(UTC).date()`` is not the user's day (ADR-0008): just after
    local midnight the UTC date is still yesterday, and every date-relative
    fixture below would be off by one for a full half-hour. Derive the same
    user-local day the Clock gives the routes so UTC != local still passes.
    """
    global TODAY
    TODAY = await user_today(db, sample_user.id)
    yield


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _block(user_id: str, *, status: str = "planned") -> TimeBlock:
    start = datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=0)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=45),
        status=status,
    )


def _task(
    user_id: str, *, status: str = "confirmed", due_date=None, title: str = "Run twice this week"
) -> Task:
    return Task(
        user_id=user_id,
        title=title,
        status=status,
        scheduled_date=TODAY,
        due_date=due_date,
    )


async def _overdue_task(db, user_id: str) -> Task:
    task = _task(user_id, due_date=TODAY - timedelta(days=1))
    db.add(task)
    await db.flush()
    return task


@pytest.mark.asyncio
async def test_day_review_lists_items_and_the_honest_label(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.get("/api/coaching/day", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    assert [item["title"] for item in body["items"]] == ["Deep work"]
    assert body["unresolved_count"] == 1
    plan = body["plan_vs_actual"]
    assert plan["planned_minutes"] == 45
    assert plan["away_minutes"] == 0
    assert plan["label"] == "away 0 of 45"
    assert "focused" not in str(body).lower()


@pytest.mark.asyncio
async def test_done_is_one_tap_and_needs_no_reason(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_type": "time_block", "ref_id": block.id, "outcome": "done"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["item"]["disposition"]["status"] == "done"
    assert body["item"]["disposition"]["reason"] is None
    assert body["next_step"]


@pytest.mark.asyncio
async def test_moved_without_a_destination_still_parses_for_android(client, db, sample_user):
    """The phone's check-back sends no destination; it must not be a 400 (#207)."""
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_type": "task", "ref_id": task.id, "outcome": "moved"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["item"]["disposition"]["status"] == "moved"
    assert body["item"]["disposition"]["reason"] is None
    assert body["item"]["disposition"]["destination"] is None
    assert body["item"]["disposition"]["resolution_day"] == TODAY.isoformat()
    # Legacy means recorded, not rescheduled.
    await db.refresh(task)
    assert task.scheduled_date == TODAY


@pytest.mark.asyncio
async def test_moved_with_a_destination_reschedules_and_reports_both_fields(
    client, db, sample_user
):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()
    tomorrow = TODAY + timedelta(days=1)

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_type": "task",
            "ref_id": task.id,
            "outcome": "moved",
            "reason": "capacity",
            "note": "work exploded",
            "day": TODAY.isoformat(),
            "destination": {"scheduled_date": tomorrow.isoformat(), "scheduled_time": "09:30"},
        },
    )

    assert response.status_code == 200
    disposition = response.json()["item"]["disposition"]
    assert disposition["status"] == "moved"
    assert disposition["reason"] == "capacity"
    assert disposition["note"] == "work exploded"
    assert disposition["resolution_day"] == TODAY.isoformat()
    assert disposition["destination"] == {
        "ref_type": "task",
        "scheduled_date": tomorrow.isoformat(),
        "scheduled_time": "09:30",
        "backlog": False,
    }
    await db.refresh(task)
    assert task.scheduled_date == tomorrow
    assert task.scheduled_time.isoformat() == "09:30:00"


@pytest.mark.asyncio
async def test_day_route_returns_the_destination_and_resolution_day(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    later = datetime.combine(TODAY, datetime.min.time()).replace(hour=11, minute=0)

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_id": block.id,
            "outcome": "moved",
            "day": TODAY.isoformat(),
            "destination": {
                "starts_at": later.isoformat(),
                "ends_at": (later + timedelta(minutes=45)).isoformat(),
            },
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["item"]["disposition"]["destination"]["starts_at"].startswith(
        later.isoformat()
    )

    day = await client.get(
        f"/api/coaching/day?date={TODAY.isoformat()}",
        headers=_headers(sample_user.id),
    )

    assert day.status_code == 200
    item = next(row for row in day.json()["items"] if row["ref_id"] == block.id)
    assert item["minutes"] == 45
    assert item["disposition"]["resolution_day"] == TODAY.isoformat()
    assert item["disposition"]["destination"]["ref_type"] == "time_block"


@pytest.mark.asyncio
async def test_a_bad_destination_is_a_clear_400(client, db, sample_user):
    task = _task(sample_user.id)
    block = _block(sample_user.id)
    db.add_all([task, block])
    await db.flush()

    missing_date = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_id": task.id, "outcome": "moved", "destination": {}},
    )
    assert missing_date.status_code == 400
    assert "scheduled_date" in missing_date.json()["detail"]

    backwards = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_id": block.id,
            "outcome": "moved",
            "destination": {
                "starts_at": "2026-10-23T10:00:00",
                "ends_at": "2026-10-23T09:00:00",
            },
        },
    )
    assert backwards.status_code == 400
    assert "end after" in backwards.json()["detail"]

    bad_scope = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_id": block.id,
            "outcome": "moved",
            "destination": {
                "starts_at": "2026-10-23T09:00:00",
                "ends_at": "2026-10-23T10:00:00",
                "scope": "sometimes",
            },
        },
    )
    assert bad_scope.status_code == 400
    assert "scope" in bad_scope.json()["detail"]

    unknown = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_id": "does-not-exist", "outcome": "done"},
    )
    assert unknown.status_code == 400
    assert "was found" in unknown.json()["detail"]


@pytest.mark.asyncio
async def test_dropped_needs_no_reason(client, db, sample_user):
    """#223: the cancel gesture is the record; a reason is optional."""
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_id": block.id, "outcome": "dropped", "day": TODAY.isoformat()},
    )

    assert response.status_code == 200, response.text
    disposition = response.json()["item"]["disposition"]
    assert disposition["status"] == "dropped"
    assert disposition["reason"] is None
    await db.refresh(block)
    assert block.status == "cancelled"


@pytest.mark.asyncio
async def test_drop_scope_and_reason_validation_is_a_clear_400(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    url = "/api/coaching/dispositions"
    headers = _headers(sample_user.id)

    bad_scope = await client.post(
        url, headers=headers, json={"ref_id": block.id, "outcome": "dropped", "scope": "sometimes"}
    )
    assert bad_scope.status_code == 400
    assert "drop scope" in bad_scope.json()["detail"]

    scope_on_done = await client.post(
        url, headers=headers, json={"ref_id": block.id, "outcome": "done", "scope": "all"}
    )
    assert scope_on_done.status_code == 400
    assert "only applies when dropping" in scope_on_done.json()["detail"]

    scope_on_move = await client.post(
        url, headers=headers, json={"ref_id": block.id, "outcome": "moved", "scope": "this"}
    )
    assert scope_on_move.status_code == 400
    assert "only applies when dropping" in scope_on_move.json()["detail"]

    unknown_reason = await client.post(
        url, headers=headers, json={"ref_id": block.id, "outcome": "dropped", "reason": "nope"}
    )
    assert unknown_reason.status_code == 400
    assert "Unknown coaching reason" in unknown_reason.json()["detail"]


@pytest.mark.asyncio
async def test_drop_scope_this_cancels_one_occurrence_of_a_series(client, db, sample_user):
    """The cancel popover's scope reaches the planner's own scoped delete."""
    headers = _headers(sample_user.id)
    start = datetime.combine(TODAY, datetime.min.time()).replace(hour=9)
    created = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "title": "Morning writing",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=1)).isoformat(),
            "recurrence": {"freq": "weekly", "weekdays": [0, 1, 2, 3, 4, 5, 6]},
        },
    )
    assert created.status_code == 200, created.text
    slot_id = created.json()["id"]

    response = await client.post(
        "/api/coaching/dispositions",
        headers=headers,
        json={
            "ref_id": slot_id,
            "outcome": "dropped",
            "scope": "this",
            "day": TODAY.isoformat(),
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["item"]["disposition"]["status"] == "dropped"
    cancelled = await db.get(TimeBlock, slot_id)
    await db.refresh(cancelled)
    assert cancelled.status == "cancelled"

    tomorrow = TODAY + timedelta(days=1)
    day = await client.get(f"/api/planner/day?date={tomorrow.isoformat()}", headers=headers)
    assert day.status_code == 200, day.text
    tomorrow_blocks = day.json()["scheduled_blocks"]
    assert [block["status"] for block in tomorrow_blocks] == ["planned"]


@pytest.mark.asyncio
async def test_skip_defers_one_day_without_touching_the_task(client, db, sample_user):
    task = await _overdue_task(db, sample_user.id)
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, task, today=TODAY
    )
    assert suggestion is not None

    response = await client.post(
        f"/api/coaching/check-backs/{suggestion.id}/skip",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["skipped"] is True
    suppressed = datetime.fromisoformat(body["suppressed_until"])
    # The deferral ends at the user's next local midnight, so compare the instant
    # (which may fall on the previous UTC date) rather than its UTC date.
    expected, _ = await day_bounds(db, sample_user.id, TODAY + timedelta(days=1))
    assert suppressed == expected

    await db.refresh(suggestion)
    assert suggestion.status == "dismissed"
    await db.refresh(task)
    assert task.status != "done"

    state = (
        await db.execute(
            select(CoachingSignalState).where(
                CoachingSignalState.user_id == sample_user.id,
                CoachingSignalState.kind == "task_overdue",
            )
        )
    ).scalar_one()
    assert state.suppressed_until is not None
    assert state.last_outcome is None  # a skip is not an outcome


@pytest.mark.asyncio
async def test_skip_rejects_another_users_check_back(client, db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    task = await _overdue_task(db, other.id)
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, other.id, task, today=TODAY
    )
    assert suggestion is not None

    response = await client.post(
        f"/api/coaching/check-backs/{suggestion.id}/skip",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_device_today_returns_the_line_items_and_digest(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.get("/api/coaching/device/today", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    assert body["as_of"]
    assert body["day_line"]["date"] == TODAY.isoformat()
    assert body["day_line"]["zero"] is (body["day_line"]["line"] is None)
    assert [item["title"] for item in body["items"]] == ["Deep work"]
    assert body["digest"]["cap"] == 3


@pytest.mark.asyncio
async def test_device_preferences_are_read_only_and_list_the_methods(client, db, sample_user):
    response = await client.get(
        "/api/coaching/device/preferences", headers=_headers(sample_user.id)
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body["families"]) == {
        "journal",
        "calendar_timetable",
        "activity_health",
        "cycle",
    }
    assert body["families"]["activity_health"] is False
    assert body["push_level"] == 3
    assert [method["key"] for method in body["methods"]] == [
        "anchor_if_then",
        "smallest_step",
        "obstacle_contrast",
        "coping_plan",
        "fresh_start",
    ]
    assert all(method["enabled"] for method in body["methods"])


@pytest.mark.asyncio
async def test_day_line_route_reports_zero_and_segments(client, db, sample_user):
    response = await client.get("/api/coaching/device/today", headers=_headers(sample_user.id))
    body = response.json()
    assert body["day_line"]["zero"] is True
    assert body["day_line"]["segments"] == []


# --- the weekly review (#188) ------------------------------------------------

REVIEW_KEYS = {
    "id",
    "week_start",
    "week_end",
    "step",
    "numbers",
    "pattern",
    "change",
    "behaviour",
    "as_of",
}


@pytest.mark.asyncio
async def test_reading_the_current_review_is_a_404_and_creates_nothing(client, db, sample_user):
    response = await client.get("/api/coaching/review/current", headers=_headers(sample_user.id))

    assert response.status_code == 404
    rows = (await db.execute(select(CoachWeeklyReview))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_starting_the_review_returns_the_exact_wire_shape(client, db, sample_user):
    response = await client.post(
        "/api/coaching/review/start", headers=_headers(sample_user.id), json={}
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == REVIEW_KEYS
    assert body["step"] == 1
    assert set(body["numbers"]) == {"planned", "done", "moved", "dropped", "open"}
    assert body["pattern"]["sample_size"] >= 0
    assert body["week_end"] > body["week_start"]
    assert body["as_of"]

    # The read now returns the started draft rather than creating another one.
    read = await client.get("/api/coaching/review/current", headers=_headers(sample_user.id))
    assert read.status_code == 200
    assert read.json()["id"] == body["id"]
    rows = (await db.execute(select(CoachWeeklyReview))).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_review_rejects_skipping_a_step(client, db, sample_user):
    started = await client.post(
        "/api/coaching/review/start", headers=_headers(sample_user.id), json={}
    )
    week_start = started.json()["week_start"]

    response = await client.post(
        "/api/coaching/review/answer",
        headers=_headers(sample_user.id),
        json={"week_start": week_start, "step": 3, "answer": {"change": "Too early"}},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_review_answers_all_four_steps_and_sets_one_behaviour(client, db, sample_user):
    started = await client.post(
        "/api/coaching/review/start", headers=_headers(sample_user.id), json={}
    )
    week_start = started.json()["week_start"]
    headers = _headers(sample_user.id)

    for step, answer in (
        (1, {}),
        (2, {}),
        (3, {"change": "Run before work"}),
        (
            4,
            {
                "text": "Run twice this week",
                "anchor": "After I pour my morning coffee",
                "bad_day_minimum": "Ten minutes counts",
                "if_then": "If it rains, I use the treadmill",
            },
        ),
    ):
        response = await client.post(
            "/api/coaching/review/answer",
            headers=headers,
            json={"week_start": week_start, "step": step, "answer": answer},
        )
        assert response.status_code == 200, response.text

    body = response.json()
    assert body["step"] == 5
    assert body["change"] == "Run before work"
    assert body["behaviour"]["anchor"] == "After I pour my morning coffee"
    assert body["behaviour"]["series_id"]

    # A retry of step four is a correction, not a second behaviour.
    retry = await client.post(
        "/api/coaching/review/answer",
        headers=headers,
        json={
            "week_start": week_start,
            "step": 4,
            "answer": {
                "text": "Walk ten minutes",
                "anchor": "After lunch",
                "bad_day_minimum": "Five minutes",
                "if_then": "If it rains, walk inside",
            },
        },
    )
    assert retry.status_code == 200
    assert retry.json()["behaviour"]["text"] == "Walk ten minutes"


@pytest.mark.asyncio
async def test_another_users_review_is_invisible_through_the_api(client, db, sample_user):
    from app.core.models import User

    other = User(email="api-review-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    first = await client.post(
        "/api/coaching/review/start", headers=_headers(sample_user.id), json={}
    )
    second = await client.post("/api/coaching/review/start", headers=_headers(other.id), json={})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] != second.json()["id"]

    read_first = await client.get("/api/coaching/review/current", headers=_headers(sample_user.id))
    read_second = await client.get("/api/coaching/review/current", headers=_headers(other.id))
    assert read_first.json()["id"] == first.json()["id"]
    assert read_second.json()["id"] == second.json()["id"]


@pytest.mark.asyncio
async def test_day_line_route_returns_the_shared_snapshot(client, sample_user):
    response = await client.get("/api/coaching/day-line", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    assert body["line"] is None
    assert body["segments"] == []
    assert body["zero"] is True
    # The native clients read `as_of`; it must stay a real instant.
    assert datetime.fromisoformat(body["as_of"]).tzinfo is not None


@pytest.mark.asyncio
async def test_day_line_route_carries_semantic_segments(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_type": "time_block", "ref_id": block.id, "outcome": "done"},
    )

    response = await client.get("/api/coaching/day-line", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["line"] == "1 done"
    assert body["segments"] == [{"kind": "done", "text": "1 done"}]
    assert body["zero"] is False


@pytest.mark.asyncio
async def test_day_line_route_reads_the_requested_day(client, db, sample_user):
    yesterday = TODAY - timedelta(days=1)
    start = datetime.combine(yesterday, datetime.min.time()).replace(hour=9)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Yesterday's focus",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=45),
        status="planned",
    )
    db.add(block)
    await db.flush()
    await dispositions.set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="done",
        reason="no-cue",
    )

    response = await client.get(
        f"/api/coaching/day-line?date={yesterday.isoformat()}",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == yesterday.isoformat()
    assert body["line"] == "1 done"


@pytest.mark.asyncio
async def test_day_line_route_accepts_a_device_token(client, sample_user):
    code = (await client.post("/api/wellbeing/link", headers=_headers(sample_user.id))).json()[
        "code"
    ]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    token = exchange.json()["token"]

    response = await client.get(
        "/api/coaching/day-line", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert response.json()["zero"] is True
