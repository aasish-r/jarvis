"""T2 (#240): a repeat rule on a task creates an internal series anchor plus
today's ordinary occurrence row.

These tests drive the real HTTP seam (the create/update dispatcher behind
``POST/PATCH /api/tasks``) and the shared read/filter contract. The anchor is
internal: every assertion about it goes through a task read or the documented
series-created create response, never through a user-facing series object.

Create-response contract pinned here: a request whose first rule date is today
returns the ordinary ``TaskResponse`` for today's row; a future-start rule
creates no row and returns the documented series-created payload
(``series_id``, ``repeat``, ``repeat_label``, ``first_occurrence_date``) instead.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.core.time import today as today_helper
from app.domains.tasks.models import Task, TaskSeries

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "series@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def _tasks(db, user_id: str) -> list[Task]:
    return list((await db.execute(select(Task).where(Task.user_id == user_id))).scalars().all())


async def _series(db, user_id: str) -> list[TaskSeries]:
    return list(
        (await db.execute(select(TaskSeries).where(TaskSeries.user_id == user_id))).scalars().all()
    )


def _ordinal(value: int) -> str:
    suffix = "th" if 10 <= value % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


# --- Create: today's occurrence ---------------------------------------------


async def test_create_daily_repeat_creates_only_todays_ordinary_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)

    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={
            "title": "Work out",
            "repeat": {"freq": "daily"},
            "scheduled_time": "07:00",
            "priority": 2,
            "estimated_minutes": 30,
        },
    )

    assert res.status_code == 200, res.text
    body = res.json()
    # The ordinary TaskResponse every existing client already knows.
    assert body["title"] == "Work out"
    assert body["status"] == "scheduled"
    assert body["scheduled_date"] == today_d.isoformat()
    assert body["scheduled_time"] == "07:00:00"
    assert body["priority"] == 2
    assert body["estimated_minutes"] == 30
    assert body["reference_number"] == 1000
    assert body["series_id"] is not None
    assert body["missed"] is False
    # Read contract: the rule, its human label, and the anchor's first date.
    assert body["repeat"] == {
        "cadence": "date_set",
        "period": None,
        "target_count": None,
        "freq": "daily",
        "interval": 1,
        "weekdays": [],
        "month_day": None,
        "until": None,
        "count": None,
        "start_date": today_d.isoformat(),
    }
    assert body["repeat_label"] == "Daily"

    tasks = await _tasks(db, user_id)
    assert len(tasks) == 1
    assert tasks[0].series_id == body["series_id"]
    assert tasks[0].scheduled_date == today_d

    series = await _series(db, user_id)
    assert len(series) == 1
    assert series[0].freq == "daily"
    assert series[0].start_date == today_d
    assert series[0].materialized_through == today_d
    assert series[0].ended_at is None


async def test_create_weekly_repeat_converts_weekdays_to_a_mask_and_labels_it(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    today_weekday = today_d.weekday()
    weekdays = sorted({today_weekday, (today_weekday + 2) % 7, (today_weekday + 4) % 7})

    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Meditate", "repeat": {"freq": "weekly", "weekdays": weekdays}},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["scheduled_date"] == today_d.isoformat()
    assert body["repeat"]["weekdays"] == weekdays
    assert body["repeat_label"] == ", ".join(WEEKDAY_LABELS[day] for day in weekdays)

    series = await _series(db, user_id)
    assert len(series) == 1
    assert series[0].dow_mask is not None and len(series[0].dow_mask) == 7


# --- Create: future-start rule ----------------------------------------------


def _next_monthly_start(today_d: date) -> tuple[int, date]:
    """A month day whose next occurrence is strictly after ``today_d`` (independent of
    the recurrence helper under test)."""
    if today_d.day < 28:
        month_day = today_d.day + 1
        return month_day, date(today_d.year, today_d.month, month_day)
    return 1, (today_d.replace(day=1) + timedelta(days=32)).replace(day=1)


async def test_future_start_rule_creates_the_anchor_and_no_row(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    month_day, expected_first = _next_monthly_start(today_d)

    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Pay rent", "repeat": {"freq": "monthly", "month_day": month_day}},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    # Documented series-created payload: no invented future task row. The
    # completed-match context pair is additive on every create variant (#313);
    # it is null here because this user has no similar completed task.
    assert set(body) == {
        "series_id",
        "repeat",
        "repeat_label",
        "first_occurrence_date",
        "completed_match",
        "completed_match_note",
    }
    assert "id" not in body
    assert body["series_id"] is not None
    assert body["repeat"]["freq"] == "monthly"
    assert body["repeat"]["month_day"] == month_day
    assert body["repeat_label"] == f"Monthly on the {_ordinal(month_day)}"
    assert body["first_occurrence_date"] == expected_first.isoformat()

    assert await _tasks(db, user_id) == []
    series = await _series(db, user_id)
    assert len(series) == 1
    assert series[0].start_date == expected_first
    assert series[0].materialized_through == today_d


# --- Create: one-off responses are unchanged ---------------------------------


async def test_one_off_create_response_is_unchanged(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post("/api/tasks", headers=headers, json={"title": "Buy milk"})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["id"]
    assert body["title"] == "Buy milk"
    assert body["status"] == "confirmed"
    assert body["series_id"] is None
    assert body["repeat"] is None
    assert body["repeat_label"] is None
    assert body["missed"] is False


# --- Create: validation -------------------------------------------------------


@pytest.mark.parametrize(
    ("repeat", "expected_detail"),
    [
        ({"freq": "yearly"}, "unknown repeat frequency"),
        ({"freq": "daily", "weekdays": [0]}, "only a weekly repeat may set a weekday mask"),
        ({"freq": "weekly"}, "weekly repeat requires at least one weekday"),
        ({"freq": "monthly"}, "monthly repeat requires a day of the month between 1 and 31"),
        ({"freq": "monthly", "month_day": 32}, "between 1 and 31"),
        ({"freq": "weekly", "month_day": 3}, "only a monthly repeat may set a day of the month"),
        ({"freq": "daily", "interval": 0}, "repeat interval must be at least 1"),
        ({"freq": "daily", "count": 0}, "repeat count must be at least 1"),
        ({"freq": "daily", "until": "2020-01-01"}, "repeat end date must not be in the past"),
    ],
)
async def test_invalid_repeat_is_a_clear_4xx(client, auth_and_user, repeat, expected_detail):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": repeat}
    )

    assert res.status_code == 400, res.text
    assert expected_detail in res.json()["detail"]


async def test_rule_that_ends_before_its_first_occurrence_is_rejected(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    month_day, _ = _next_monthly_start(today_d)

    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={
            "title": "Pay rent",
            "repeat": {"freq": "monthly", "month_day": month_day, "until": today_d.isoformat()},
        },
    )

    assert res.status_code == 400, res.text
    assert "no occurrence" in res.json()["detail"]
    assert await _tasks(db, user_id) == []
    assert await _series(db, user_id) == []


# --- Update: rule from now, stop signal --------------------------------------


async def test_update_repeat_changes_the_anchor_and_keeps_the_existing_row(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]
    today_weekday = today_d.weekday()

    res = await client.patch(
        f"/api/tasks/{task_id}",
        headers=headers,
        json={"repeat": {"freq": "weekly", "weekdays": [today_weekday]}},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["repeat"]["freq"] == "weekly"
    assert body["repeat_label"] == WEEKDAY_LABELS[today_weekday]
    assert body["series_id"] == created.json()["series_id"]

    tasks = await _tasks(db, user_id)
    assert len(tasks) == 1  # the already-materialized row keeps its date
    series = await _series(db, user_id)
    assert len(series) == 1
    assert series[0].freq == "weekly"
    assert series[0].start_date == today_d
    assert series[0].ended_at is None


async def test_update_repeat_null_stores_the_stop_signal(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]

    res = await client.patch(f"/api/tasks/{task_id}", headers=headers, json={"repeat": None})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["repeat"] is None
    assert body["repeat_label"] is None
    assert body["series_id"] == created.json()["series_id"]
    series = await _series(db, user_id)
    assert series[0].ended_at is not None


async def test_update_repeat_on_a_one_off_task_is_rejected(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post("/api/tasks", headers=headers, json={"title": "Buy milk"})

    res = await client.patch(
        f"/api/tasks/{created.json()['id']}",
        headers=headers,
        json={"repeat": {"freq": "daily"}},
    )

    assert res.status_code == 400, res.text
    assert "not part of a repeating series" in res.json()["detail"]
    assert await _series(db, user_id) == []


# --- Reads: missed flag, recurring filter ------------------------------------


async def test_missed_flag_is_derived_from_the_auto_skip_timestamp(client, auth_and_user, db):
    headers, user_id = auth_and_user
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    task_id = created.json()["id"]

    # A user skip leaves the timestamp NULL: honest "Skipped", never "Missed".
    skipped = await client.post(
        f"/api/tasks/{task_id}/skip", headers=headers, json={"reason": "sick"}
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["status"] == "skipped"
    assert skipped.json()["missed"] is False

    task = await db.get(Task, task_id)
    task.auto_skipped_at = datetime.now(UTC)
    await db.flush()

    read = await client.get(f"/api/tasks/{task_id}", headers=headers)
    assert read.status_code == 200, read.text
    assert read.json()["status"] == "skipped"
    assert read.json()["missed"] is True


async def test_recurring_filter_runs_through_the_shared_task_filter(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    one_off = await client.post("/api/tasks", headers=headers, json={"title": "Buy milk"})
    recurring = await client.post(
        "/api/tasks", headers=headers, json={"title": "Work out", "repeat": {"freq": "daily"}}
    )
    one_off_id = one_off.json()["id"]
    recurring_id = recurring.json()["id"]

    only_recurring = await client.get("/api/tasks", headers=headers, params={"recurring": "true"})
    assert only_recurring.status_code == 200, only_recurring.text
    assert [task["id"] for task in only_recurring.json()] == [recurring_id]

    only_one_off = await client.get("/api/tasks", headers=headers, params={"recurring": "false"})
    assert only_one_off.status_code == 200, only_one_off.text
    assert [task["id"] for task in only_one_off.json()] == [one_off_id]

    week = await client.get(
        "/api/tasks/week",
        headers=headers,
        params={"date": today_d.isoformat(), "recurring": "true"},
    )
    assert week.status_code == 200, week.text
    assert [task["id"] for task in week.json()] == [recurring_id]


# --- Plannable-day bug: skipped past-dated tasks are not owed -----------------


async def test_plannable_day_does_not_offer_skipped_past_dated_tasks(db, sample_user):
    from app.domains.tasks.service import plannable_tasks

    today_d = await today_helper(db, sample_user.id)
    skipped_scheduled = Task(
        user_id=sample_user.id,
        title="Skipped scheduled yesterday",
        status="skipped",
        scheduled_date=today_d - timedelta(days=1),
    )
    skipped_due = Task(
        user_id=sample_user.id,
        title="Skipped due yesterday",
        status="skipped",
        due_date=today_d - timedelta(days=1),
    )
    owed_one_off = Task(
        user_id=sample_user.id,
        title="Confirmed overdue",
        status="confirmed",
        scheduled_date=today_d - timedelta(days=2),
    )
    scheduled_today = Task(
        user_id=sample_user.id,
        title="Scheduled today",
        status="scheduled",
        scheduled_date=today_d,
    )
    db.add_all([skipped_scheduled, skipped_due, owed_one_off, scheduled_today])
    await db.flush()

    titles = [task.title for task in await plannable_tasks(db, sample_user.id, today_d)]

    assert "Skipped scheduled yesterday" not in titles
    assert "Skipped due yesterday" not in titles
    assert "Confirmed overdue" in titles
    assert "Scheduled today" not in titles


async def test_series_created_today_is_scheduled_not_owed(db, sample_user):
    """Today's occurrence is today's plan, not the plannable rail (planner parity)."""
    from app.domains.tasks.service import plannable_tasks

    today_d = await today_helper(db, sample_user.id)
    task = Task(
        user_id=sample_user.id,
        title="Today's run",
        status="scheduled",
        scheduled_date=today_d,
        scheduled_time=time(7, 0),
    )
    db.add(task)
    await db.flush()

    assert await plannable_tasks(db, sample_user.id, today_d) == []


# --- Capability seam: the Assistant rides the same dispatcher -----------------


async def test_create_capability_accepts_repeat_and_returns_todays_task(db, sample_user):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.ai.capabilities.tasks import CreateTaskInput
    from app.domains.tasks.recurrence import RepeatRuleInput

    today_d = await today_helper(db, sample_user.id)
    capability = build_default_registry().get("tasks.create")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today_d),
        CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
    )

    assert result.output["task_id"]
    # A repeating create is one write: undo discards the row and the series.
    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_series"
    assert result.undo.params["series_id"]
    assert result.undo.params["occurrence_ids"] == [result.output["task_id"]]
    tasks = await _tasks(db, sample_user.id)
    assert len(tasks) == 1
    assert tasks[0].scheduled_date == today_d
    assert tasks[0].series_id is not None


async def test_create_capability_reports_a_future_start_series_without_a_row(db, sample_user):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.ai.capabilities.tasks import CreateTaskInput
    from app.domains.tasks.recurrence import RepeatRuleInput

    today_d = await today_helper(db, sample_user.id)
    month_day, expected_first = _next_monthly_start(today_d)
    capability = build_default_registry().get("tasks.create")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today_d),
        CreateTaskInput(
            title="Pay rent", repeat=RepeatRuleInput(freq="monthly", month_day=month_day)
        ),
    )

    assert result.output["task_id"] is None
    assert result.output["series_id"]
    assert result.output["first_occurrence_date"] == expected_first.isoformat()
    assert result.output["repeat_label"] == f"Monthly on the {_ordinal(month_day)}"
    # No row yet, but the creation is still undoable (discard the series).
    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_series"
    assert result.undo.params == {"series_id": result.output["series_id"], "occurrence_ids": []}
    assert await _tasks(db, sample_user.id) == []


async def test_update_capability_changes_the_rule_from_now(db, sample_user):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.ai.capabilities.tasks import CreateTaskInput, UpdateTaskInput
    from app.domains.tasks.recurrence import RepeatRuleInput

    today_d = await today_helper(db, sample_user.id)
    registry = build_default_registry()
    created = await registry.get("tasks.create").run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today_d),
        CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
    )
    result = await registry.get("tasks.update").run(
        CapabilityContext(db=db, user_id=sample_user.id, today=today_d),
        UpdateTaskInput(
            task_id=created.output["task_id"],
            repeat=RepeatRuleInput(freq="weekly", weekdays=[today_d.weekday()]),
        ),
    )

    assert result.output["task_id"] == created.output["task_id"]
    series = await _series(db, sample_user.id)
    assert series[0].freq == "weekly"
    assert series[0].dow_mask is not None


async def test_list_capability_filters_recurring(db, sample_user):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.ai.capabilities.tasks import CreateTaskInput, ListTasksInput
    from app.domains.tasks.recurrence import RepeatRuleInput

    today_d = await today_helper(db, sample_user.id)
    context = CapabilityContext(db=db, user_id=sample_user.id, today=today_d)
    registry = build_default_registry()
    await registry.get("tasks.create").run(context, CreateTaskInput(title="Buy milk"))
    await registry.get("tasks.create").run(
        context, CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily"))
    )

    result = await registry.get("tasks.list").run(context, ListTasksInput(recurring=True))

    assert [task["title"] for task in result.output["tasks"]] == ["Work out"]
