"""T6 (#278): the quota Capabilities — log a completion, change the series, undo.

The Assistant needs two gestures a quota cannot express through a task id: "I
worked out" (write the completion on the local day) and "make it 4 times"
(address the series, since a fresh quota has no occurrence row). The hidden
discard occurrence is the undo of a log, mirroring discard_series.
"""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import (
    DiscardOccurrenceInput,
    LogQuotaOccurrenceInput,
    UpdateSeriesInput,
)
from app.core.time import today as today_helper
from app.domains.tasks import service as tasks_service


def _ctx(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _quota(db, user, *, title="Work out", target=3):
    task, series = await tasks_service.create_task_with_repeat(
        db,
        user.id,
        {"title": title},
        {"cadence": "quota", "period": "week", "target_count": target},
    )
    assert task is None
    return series


async def _run(db, user, name, payload):
    capability = build_default_registry().get(name)
    model = {
        "tasks.log_quota": LogQuotaOccurrenceInput,
        "tasks.update_series": UpdateSeriesInput,
        "tasks.discard_occurrence": DiscardOccurrenceInput,
    }[name]
    return await capability.run(_ctx(db, user), model(**payload))


async def test_logging_by_title_writes_the_completion_and_reads_the_week(db, sample_user):
    user = sample_user
    series = await _quota(db, user, target=3)

    result = await _run(db, user, "tasks.log_quota", {"title": "work out"})

    assert result.output["task_id"]
    assert result.output["series_id"] == series.id
    assert result.output["status"] == "done"
    assert result.output["done_this_week"] == 1
    assert result.output["target_count"] == 3
    assert result.output["progress_label"] == "1 of 3 this week · 2 left"
    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_occurrence"
    assert result.undo.params["task_id"] == result.output["task_id"]


async def test_logging_by_series_id_with_an_explicit_day(db, sample_user):
    user = sample_user
    series = await _quota(db, user)
    today_d = await today_helper(db, user.id)

    result = await _run(db, user, "tasks.log_quota", {"series_id": series.id, "day": today_d})

    assert result.output["scheduled_date"] == today_d.isoformat()


async def test_an_unknown_or_ambiguous_title_asks_instead_of_writing(db, sample_user):
    user = sample_user
    await _quota(db, user, title="Work out")

    with pytest.raises(ValueError, match="couldn't find"):
        await _run(db, user, "tasks.log_quota", {"title": "meditate"})

    await _quota(db, user, title="Work out")
    with pytest.raises(ValueError, match="several quotas"):
        await _run(db, user, "tasks.log_quota", {"title": "work out"})


async def test_a_fixed_day_series_cannot_be_logged_as_a_quota(db, sample_user):
    user = sample_user
    _, series = await tasks_service.create_task_with_repeat(
        db, user.id, {"title": "Study"}, {"freq": "weekly", "weekdays": [0, 2, 4]}
    )

    with pytest.raises(ValueError, match="not a quota"):
        await _run(db, user, "tasks.log_quota", {"series_id": series.id})


async def test_a_second_log_on_the_same_day_counts_the_row(db, sample_user):
    user = sample_user
    await _quota(db, user)
    await _run(db, user, "tasks.log_quota", {"title": "Work out"})

    again = await _run(db, user, "tasks.log_quota", {"title": "Work out", "count": 2})

    assert again.output["count"] == 3
    assert again.output["done_this_week"] == 3


async def test_one_log_can_record_two_sessions(db, sample_user):
    user = sample_user
    await _quota(db, user)

    out = await _run(db, user, "tasks.log_quota", {"title": "Work out", "count": 2})

    assert out.output["count"] == 2
    assert out.output["done_this_week"] == 2


async def test_updating_the_series_target_and_stopping_it(db, sample_user):
    user = sample_user
    series = await _quota(db, user, target=3)

    changed = await _run(
        db,
        user,
        "tasks.update_series",
        {
            "series_id": series.id,
            "repeat": {"cadence": "quota", "period": "week", "target_count": 5},
        },
    )
    assert changed.output["target_count"] == 5
    assert changed.output["repeat_label"] == "5 times a week"
    assert changed.output["stopped"] is False

    stopped = await _run(db, user, "tasks.update_series", {"series_id": series.id, "repeat": None})
    assert stopped.output["stopped"] is True
    assert stopped.output["repeat_label"] is None


async def test_the_discard_occurrence_undo_removes_the_log(db, sample_user):
    user = sample_user
    await _quota(db, user)
    logged = await _run(db, user, "tasks.log_quota", {"title": "Work out"})

    result = await _run(db, user, "tasks.discard_occurrence", {"task_id": logged.output["task_id"]})

    assert result.output["task_id"] == logged.output["task_id"]
    task = await tasks_service.get_task(db, user.id, logged.output["task_id"])
    assert task is None or task.deleted_at is not None


async def test_discarding_a_non_quota_row_is_refused(db, sample_user):
    user = sample_user
    task = await tasks_service.create_task(db, user.id, {"title": "One off", "status": "done"})

    with pytest.raises(ValueError, match="not a quota completion"):
        await _run(db, user, "tasks.discard_occurrence", {"task_id": task.id})


async def test_updating_an_unknown_series_is_a_clear_error(db, sample_user):
    user = sample_user
    with pytest.raises(ValueError, match="not found"):
        await _run(
            db,
            user,
            "tasks.update_series",
            {"series_id": "nope", "repeat": {"cadence": "quota", "target_count": 3}},
        )


async def test_the_quota_tools_are_visible_and_the_discard_is_hidden():
    registry = build_default_registry()
    names = {tool["function"]["name"] for tool in registry.tool_definitions()}
    assert {"tasks__log_quota", "tasks__update_series"} <= names
    assert "tasks__discard_occurrence" not in names
    assert registry.get("tasks.discard_occurrence").hidden is True
