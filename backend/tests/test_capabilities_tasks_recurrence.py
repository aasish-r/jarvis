"""T8 (#244): Assistant capture over the ordinary task Capabilities.

The Assistant creates, changes and stops a repeating task through the existing
task capabilities — no new Capability, page or confirmation. These tests drive
the capability seam (which rides the single ``apply_task_action`` dispatcher) and
run the hidden undo Capability each write names, exactly as the conversation undo
route does. Series internals are read only to prove the payload reached the
domain.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.tasks import (
    BulkRescheduleInput,
    CreateTaskInput,
    DeferTaskInput,
    DeleteTaskInput,
    DiscardSeriesInput,
    ListTasksInput,
    RescheduleTaskInput,
    SkipTaskInput,
    UpdateTaskInput,
)
from app.core.time import today as today_helper
from app.domains.goals.models import Goal
from app.domains.tasks.auto_skip import auto_skip_missed_occurrences
from app.domains.tasks.materialization import materialize_occurrences
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.recurrence import RepeatRuleInput


def _context(db, user_id: str) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user_id, today=date.today())


async def _apply_undo(db, user_id: str, result):
    undo = build_default_registry().get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, user_id), params)


async def _series(db, user_id: str) -> TaskSeries:
    result = await db.execute(select(TaskSeries).where(TaskSeries.user_id == user_id))
    return result.scalars().one()


async def _create_repeat(db, user_id: str, **overrides) -> dict:
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, user_id),
            CreateTaskInput(
                title=overrides.pop("title", "Work out"),
                repeat=RepeatRuleInput(freq=overrides.pop("freq", "daily")),
                **overrides,
            ),
        )
    )
    return result.output


# --- Create: repeat rule and goal link --------------------------------------


async def test_create_capability_sends_the_repeat_rule_through_the_dispatcher(db, sample_user):
    output = await _create_repeat(db, sample_user.id)

    task = await db.get(Task, output["task_id"])
    assert task.series_id is not None
    assert task.repeat["freq"] == "daily"
    series = await _series(db, sample_user.id)
    assert (series.freq, series.interval) == ("daily", 1)
    assert series.start_date == await today_helper(db, sample_user.id)


async def test_create_capability_links_a_named_goal_to_the_series(db, sample_user):
    goal = Goal(user_id=sample_user.id, name="Get fit", category="health")
    db.add(goal)
    await db.flush()

    output = await _create_repeat(db, sample_user.id, title="Meditate", goal_id=goal.id)

    task = await db.get(Task, output["task_id"])
    series = await _series(db, sample_user.id)
    assert task.goal_id == goal.id
    assert series.goal_id == goal.id


# --- Update: rule from now, stop = null repeat ------------------------------


async def test_make_it_mon_wed_fri_updates_the_open_occurrence_rule_from_now(db, sample_user):
    output = await _create_repeat(db, sample_user.id)

    result = (
        await build_default_registry()
        .get("tasks.update")
        .run(
            _context(db, sample_user.id),
            UpdateTaskInput(
                task_id=output["task_id"],
                repeat=RepeatRuleInput(freq="weekly", weekdays=[0, 2, 4]),
            ),
        )
    )

    series = await _series(db, sample_user.id)
    assert (series.freq, series.dow_mask) == ("weekly", "M-W-F--")
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_series"

    await _apply_undo(db, sample_user.id, result)

    series = await _series(db, sample_user.id)
    assert (series.freq, series.dow_mask) == ("daily", None)


async def test_stop_repeat_with_a_null_rule_is_undoable_through_the_hidden_restore(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    series = await _series(db, sample_user.id)
    series.materialized_through = (await today_helper(db, sample_user.id)) - timedelta(days=1)
    await db.flush()

    result = (
        await build_default_registry()
        .get("tasks.update")
        .run(_context(db, sample_user.id), UpdateTaskInput(task_id=output["task_id"], repeat=None))
    )

    assert (await _series(db, sample_user.id)).ended_at is not None
    assert result.undo.capability == "tasks.restore_series"
    assert await materialize_occurrences(db, sample_user.id) == 0

    await _apply_undo(db, sample_user.id, result)

    series = await _series(db, sample_user.id)
    assert series.ended_at is None
    # The rule reads as active again, so future days generate as before.
    assert series.freq == "daily"


# --- Delete: one day only, preview copy, undo --------------------------------


async def test_delete_one_day_keeps_the_repeat_and_undo_restores_the_row(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    task_id = output["task_id"]
    series_id = (await db.get(Task, task_id)).series_id

    result = (
        await build_default_registry()
        .get("tasks.delete")
        .run(_context(db, sample_user.id), DeleteTaskInput(task_id=task_id))
    )

    assert (await db.get(Task, task_id)).deleted_at is not None
    assert (await _series(db, sample_user.id)).ended_at is None
    # The deleted day keeps occupying its unique series slot: the materializer
    # does not resurrect it while future days keep coming.
    assert await materialize_occurrences(db, sample_user.id) == 0

    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_deleted"
    await _apply_undo(db, sample_user.id, result)

    restored = await db.get(Task, task_id)
    assert restored.deleted_at is None
    assert restored.series_id == series_id
    assert (await _series(db, sample_user.id)).ended_at is None


async def test_delete_preview_says_the_repeat_continues_for_an_active_series(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    capability = build_default_registry().get("tasks.delete")

    preview = await capability.preview(
        _context(db, sample_user.id), DeleteTaskInput(task_id=output["task_id"])
    )

    assert preview.stage is True
    assert "repeat continues" in preview.summary
    assert output["task_id"] in {item.id for item in preview.items}


async def test_delete_preview_is_plain_for_a_one_off_task(db, sample_user):
    created = (
        await build_default_registry()
        .get("tasks.create")
        .run(_context(db, sample_user.id), CreateTaskInput(title="Buy milk"))
    )
    capability = build_default_registry().get("tasks.delete")

    preview = await capability.preview(
        _context(db, sample_user.id), DeleteTaskInput(task_id=created.output["task_id"])
    )

    assert preview.summary == "Delete 'Buy milk'"
    assert "repeat" not in preview.summary


async def test_delete_preview_says_the_repeat_has_stopped_after_stop(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    registry = build_default_registry()
    await registry.get("tasks.update").run(
        _context(db, sample_user.id), UpdateTaskInput(task_id=output["task_id"], repeat=None)
    )

    preview = await registry.get("tasks.delete").preview(
        _context(db, sample_user.id), DeleteTaskInput(task_id=output["task_id"])
    )

    assert "stopped" in preview.summary
    assert "continues" not in preview.summary


# --- Reads: the recurring filter -------------------------------------------


async def test_list_capability_filters_to_recurring_tasks(db, sample_user):
    repeating = await _create_repeat(db, sample_user.id)
    one_off = (
        await build_default_registry()
        .get("tasks.create")
        .run(_context(db, sample_user.id), CreateTaskInput(title="Buy milk"))
    )

    result = (
        await build_default_registry()
        .get("tasks.list")
        .run(_context(db, sample_user.id), ListTasksInput(recurring=True))
    )

    listed = {task["id"] for task in result.output["tasks"]}
    assert listed == {repeating["task_id"]}
    assert one_off.output["task_id"] not in listed


# --- "Not today": skip one occurrence, repeat continues --------------------


async def test_skip_marks_only_todays_occurrence_and_the_repeat_continues(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    registry = build_default_registry()

    result = await registry.get("tasks.skip").run(
        _context(db, sample_user.id),
        SkipTaskInput(task_id=output["task_id"], reason="Not today"),
    )

    task = await db.get(Task, output["task_id"])
    assert task.status == "skipped"
    assert (await _series(db, sample_user.id)).ended_at is None
    assert result.undo is not None and result.undo.capability == "tasks.restore"


# --- Defer collision copy ----------------------------------------------------


async def test_defer_collision_reaches_the_model_as_a_clear_error(db, sample_user):
    output = await _create_repeat(db, sample_user.id)
    series = await _series(db, sample_user.id)
    today_d = await today_helper(db, sample_user.id)
    yesterday = today_d - timedelta(days=1)
    db.add(
        Task(
            user_id=sample_user.id,
            title="Work out",
            status="scheduled",
            scheduled_date=yesterday,
            series_id=series.id,
        )
    )
    await db.flush()

    with pytest.raises(ValueError, match="already has an occurrence"):
        await (
            build_default_registry()
            .get("tasks.defer")
            .run(
                _context(db, sample_user.id),
                DeferTaskInput(task_id=output["task_id"], new_date=yesterday),
            )
        )

    row = await db.get(Task, output["task_id"])
    assert row.scheduled_date == today_d
    assert row.deferred_count == 0


# --- Model-facing copy -------------------------------------------------------


def test_capability_descriptions_teach_schedule_capture_stop_and_goal_link():
    registry = build_default_registry()

    create = registry.get("tasks.create").description.lower()
    assert "repeat" in create
    assert "every day" in create
    assert "1st" in create
    assert "goal" in create

    update = registry.get("tasks.update").description.lower()
    assert "from now" in update
    assert "null" in update and "stop" in update

    delete = registry.get("tasks.delete").description.lower()
    assert "repeat continues" in delete
    assert "stop" in delete


def test_capture_rides_the_existing_capabilities_and_scopes():
    registry = build_default_registry()

    assert registry.get("tasks.create").permission_scope is PermissionScope.write
    assert registry.get("tasks.update").permission_scope is PermissionScope.write
    assert registry.get("tasks.delete").permission_scope is PermissionScope.destructive
    assert registry.get("tasks.restore_series").hidden is True


# --- Create undo: discard the whole series, not one day ----------------------
#
# A recurring create is one write, so its undo must remove the creation: the
# occurrence rows go through the ordinary delete obligations and the internal
# anchor is ended so no future day is ever materialized. One-off create undo
# stays the ordinary per-task delete.


async def test_recurring_create_undo_discards_todays_row_and_ends_the_series(db, sample_user):
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, sample_user.id),
            CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
        )
    )
    output = result.output

    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_series"
    assert result.undo.params["series_id"] == (await _series(db, sample_user.id)).id
    assert output["task_id"] in result.undo.params["occurrence_ids"]

    await _apply_undo(db, sample_user.id, result)

    assert (await db.get(Task, output["task_id"])).deleted_at is not None
    series = await _series(db, sample_user.id)
    assert series.ended_at is not None
    # No future day is ever generated, even if the watermark is wound back.
    today_d = await today_helper(db, sample_user.id)
    series.materialized_through = today_d - timedelta(days=1)
    await db.flush()
    assert await materialize_occurrences(db, sample_user.id) == 0
    assert await auto_skip_missed_occurrences(db, sample_user.id) == 0


async def test_future_start_create_undo_leaves_no_generating_anchor(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    next_weekday = (today_d.weekday() + 1) % 7
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, sample_user.id),
            CreateTaskInput(
                title="Work out",
                repeat=RepeatRuleInput(freq="weekly", weekdays=[next_weekday]),
            ),
        )
    )

    # A future first occurrence creates no row, but it is still undoable.
    assert result.output["task_id"] is None
    assert result.output["series_id"]
    assert result.undo is not None
    assert result.undo.capability == "tasks.discard_series"
    assert result.undo.params["occurrence_ids"] == []

    await _apply_undo(db, sample_user.id, result)

    series = await _series(db, sample_user.id)
    assert series.ended_at is not None
    assert await materialize_occurrences(db, sample_user.id) == 0
    assert list((await db.execute(select(Task))).scalars()) == []


async def test_one_off_create_undo_stays_the_ordinary_delete(db, sample_user):
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(_context(db, sample_user.id), CreateTaskInput(title="Buy milk"))
    )

    assert result.undo is not None
    assert result.undo.capability == "tasks.delete"
    assert result.undo.params == {"task_id": result.output["task_id"]}

    await _apply_undo(db, sample_user.id, result)

    assert (await db.get(Task, result.output["task_id"])).deleted_at is not None


async def test_discard_series_is_idempotent(db, sample_user):
    created = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, sample_user.id),
            CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
        )
    )
    series_id = created.undo.params["series_id"]
    capability = build_default_registry().get("tasks.discard_series")

    first = await capability.run(
        _context(db, sample_user.id),
        DiscardSeriesInput(
            series_id=series_id, occurrence_ids=created.undo.params["occurrence_ids"]
        ),
    )
    second = await capability.run(
        _context(db, sample_user.id), DiscardSeriesInput(series_id=series_id)
    )

    assert first.output["task_ids"] == [created.output["task_id"]]
    assert second.output["task_ids"] == []
    series = (
        (await db.execute(select(TaskSeries).where(TaskSeries.id == series_id))).scalars().one()
    )
    assert series.ended_at is not None


async def test_discard_series_rejects_unknown_and_foreign_series(db, sample_user):
    await _create_repeat(db, sample_user.id)
    series = await _series(db, sample_user.id)
    capability = build_default_registry().get("tasks.discard_series")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(_context(db, "someone-else"), DiscardSeriesInput(series_id=series.id))
    with pytest.raises(ValueError, match="not found"):
        await capability.run(_context(db, sample_user.id), DiscardSeriesInput(series_id="missing"))

    assert series.ended_at is None


def test_discard_series_is_hidden_from_the_model():
    registry = build_default_registry()
    capability = registry.get("tasks.discard_series")

    assert capability.hidden is True
    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "tasks__discard_series" not in tool_names


# --- Series-date collisions through the Capability seam ---------------------


async def _occurrence_collision_setup(db, user_id: str):
    today_d = await today_helper(db, user_id)
    created = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, user_id),
            CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
        )
    )
    series = await _series(db, user_id)
    yesterday = today_d - timedelta(days=1)
    db.add(
        Task(
            user_id=user_id,
            title="Work out",
            status="scheduled",
            scheduled_date=yesterday,
            series_id=series.id,
        )
    )
    await db.flush()
    return created.output["task_id"], yesterday


async def test_reschedule_collision_reaches_the_model_as_a_clear_error(db, sample_user):
    task_id, yesterday = await _occurrence_collision_setup(db, sample_user.id)

    with pytest.raises(ValueError, match="already has an occurrence"):
        await (
            build_default_registry()
            .get("tasks.reschedule")
            .run(
                _context(db, sample_user.id),
                RescheduleTaskInput(task_id=task_id, scheduled_date=yesterday),
            )
        )

    assert (await db.get(Task, task_id)).scheduled_date == await today_helper(db, sample_user.id)


async def test_bulk_reschedule_collision_reaches_the_model_as_a_clear_error(db, sample_user):
    task_id, yesterday = await _occurrence_collision_setup(db, sample_user.id)

    with pytest.raises(ValueError, match="already has an occurrence"):
        await (
            build_default_registry()
            .get("tasks.bulk_reschedule")
            .run(
                _context(db, sample_user.id),
                BulkRescheduleInput(ids=[task_id], scheduled_date=yesterday),
            )
        )


# --- Assistant read contract: the summary carries the repeat fields ---------


async def test_create_capability_output_carries_the_repeat_fields(db, sample_user):
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(
            _context(db, sample_user.id),
            CreateTaskInput(title="Work out", repeat=RepeatRuleInput(freq="daily")),
        )
    )

    assert result.output["series_id"]
    assert result.output["repeat_label"] == "Daily"
    assert result.output["missed"] is False


async def test_create_capability_one_off_output_stays_backward_compatible(db, sample_user):
    result = (
        await build_default_registry()
        .get("tasks.create")
        .run(_context(db, sample_user.id), CreateTaskInput(title="Buy milk"))
    )

    assert result.output["task_id"]
    assert result.output["title"] == "Buy milk"
    assert result.output["repeat_label"] is None
    assert result.output["series_id"] is None
    assert result.output["missed"] is False


async def test_list_capability_summaries_carry_series_fields_and_missed(db, sample_user):
    repeating = await _create_repeat(db, sample_user.id)
    series = await _series(db, sample_user.id)
    row = await db.get(Task, repeating["task_id"])
    row.auto_skipped_at = datetime.now(UTC)
    await db.flush()
    await (
        build_default_registry()
        .get("tasks.create")
        .run(_context(db, sample_user.id), CreateTaskInput(title="Buy milk"))
    )

    result = (
        await build_default_registry()
        .get("tasks.list")
        .run(_context(db, sample_user.id), ListTasksInput(recurring=True))
    )

    summary = result.output["tasks"][0]
    assert summary["series_id"] == series.id
    assert summary["repeat_label"] == "Daily"
    assert summary["missed"] is True


def test_create_task_repeat_description_explains_count_per_week():
    """The Assistant's tool schema has to say how "3 times a week" is captured."""
    from app.ai.capabilities.tasks import CreateTaskInput

    description = CreateTaskInput.model_fields["repeat"].description or ""
    assert "times a week" in description
    assert "weekly" in description
    assert "which days" in description
