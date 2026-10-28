"""Unit tests for the undo-protocol seam.

``jsonable`` is the one coercion every snapshot and audit payload crosses, and
``snapshot`` is the one shape a hidden restore capability can set back onto a
row. These pin both contracts against real domain models without touching a
database.
"""

from datetime import date, datetime, time

from app.ai.serialization import jsonable, snapshot, snapshot_touched
from app.domains.tasks.models import Task

# Task columns that are not part of a restorable state, plus the framework set
# that `snapshot` always drops.
_TASK_NON_RESTORABLE = {
    "reference_number",
    "source_id",
    "goal_id",
    "series_id",
    "ai_reasoning",
    "effort_level",
    "effort_category",
}
_TASK_RESTORABLE = {
    "title",
    "description",
    "priority",
    "life_area",
    "due_date",
    "estimated_minutes",
    "status",
    "scheduled_date",
    "scheduled_time",
    "sort_rank",
    "deferred_count",
    "completed_at",
    "deleted_at",
    "board_rank",
    "note_color",
    "added_by",
    "auto_skipped_at",
    "quota_target",
    "quota_count",
}


def _task() -> Task:
    return Task(
        id="task-1",
        user_id="user-1",
        reference_number=1000,
        title="Write the plan",
        description="first draft",
        priority=2,
        life_area="work",
        due_date=date(2026, 9, 21),
        estimated_minutes=45,
        status="pending",
        scheduled_date=date(2026, 9, 20),
        scheduled_time=time(9, 30),
        sort_rank=5,
        deferred_count=1,
        completed_at=datetime(2026, 9, 19, 12, 0),
        created_at=datetime(2026, 9, 1, 8, 0),
        updated_at=datetime(2026, 9, 2, 8, 0),
    )


def test_jsonable_isoformats_dates_times_and_datetimes():
    assert jsonable(date(2026, 9, 20)) == "2026-09-20"
    assert jsonable(time(9, 30)) == "09:30:00"
    assert jsonable(datetime(2026, 9, 20, 9, 30)) == "2026-09-20T09:30:00"


def test_jsonable_recurses_into_dicts_and_lists():
    payload = {"due": date(2026, 9, 20), "tags": [date(2026, 9, 21)]}

    assert jsonable(payload) == {"due": "2026-09-20", "tags": ["2026-09-21"]}


def test_jsonable_passes_json_scalars_through():
    assert jsonable("text") == "text"
    assert jsonable(3) == 3
    assert jsonable(True) is True
    assert jsonable(None) is None


def test_snapshot_captures_only_the_restorable_columns():
    result = snapshot(_task(), exclude=_TASK_NON_RESTORABLE)

    assert set(result) == _TASK_RESTORABLE


def test_snapshot_always_drops_framework_columns():
    result = snapshot(_task(), exclude=set())

    assert {"id", "user_id", "created_at", "updated_at"}.isdisjoint(result)


def test_snapshot_drops_fields_the_write_did_not_touch():
    result = snapshot(_task(), exclude=_TASK_NON_RESTORABLE | {"title"})

    assert "title" not in result
    assert "description" in result


def test_snapshot_round_trips_a_models_restorable_fields():
    task = _task()

    result = snapshot(task, exclude=_TASK_NON_RESTORABLE)

    for field in _TASK_RESTORABLE:
        assert result[field] == jsonable(getattr(task, field))


def test_snapshot_touched_captures_only_the_named_columns():
    result = snapshot_touched(_task(), {"title", "status"})

    assert set(result) == {"title", "status"}


def test_snapshot_touched_never_captures_framework_columns():
    result = snapshot_touched(_task(), {"id", "user_id", "created_at", "updated_at", "title"})

    assert set(result) == {"title"}
