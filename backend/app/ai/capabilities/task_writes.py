"""The task write/undo cycle, owned in one place.

Every undoable task write runs the same six steps: load the owned row (404 when
absent), snapshot the columns the action is about to change, dispatch the action
through the domain's one ``apply_task_action`` dispatcher, reload, shape a
``TaskMutationOutput``, and return an ``UndoSpec`` pointing at the hidden
``tasks.restore`` capability. This module owns that cycle so a write runner only
names an action, and ``TASK_WRITE_RULES`` is the one table of "what each action
writes" — restated once instead of once per capability.

The field lists mirror the columns ``app.domains.tasks.service`` sets for each
action. If a handler starts writing another column, add it to that action's rule
or the old value stops being restored.

Scope note: this undo captures the *named* row only. Two actions can implicitly
rewrite more than the row they name — ``reorder`` may renumber a whole priority
band through the domain service's ``_rebalance_band``, and life-area resolution
derives ``life_area`` from the row's goal. Capturing sibling rows is deliberately
not done here; this module does not "fix" that.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel

from app.ai.capabilities.contract import CapabilityContext, CapabilityResult, UndoSpec
from app.ai.serialization import snapshot_touched
from app.domains.tasks import service as tasks_service
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.recurrence import OCCURRENCE_TEMPLATE_FIELDS, SERIES_RULE_FIELDS


class TaskSummary(BaseModel):
    id: str
    title: str
    status: str
    priority: int
    life_area: str
    due_date: date | None = None
    scheduled_date: date | None = None
    estimated_minutes: int | None = None
    series_id: str | None = None
    repeat_label: str | None = None
    missed: bool = False
    #: A quota log row's counted completions; null for every other task.
    count: int | None = None


class TaskMutationOutput(TaskSummary):
    """A task write's result: the summary plus the id the model should act on."""

    task_id: str


def summarize_task(task: Task) -> TaskSummary:
    return TaskSummary(
        id=task.id,
        title=task.title,
        status=task.status,
        priority=task.priority,
        life_area=task.life_area,
        due_date=task.due_date,
        scheduled_date=task.scheduled_date,
        estimated_minutes=task.estimated_minutes,
        series_id=task.series_id,
        repeat_label=task.repeat_label,
        missed=task.missed,
        count=task.count,
    )


def task_output(task: Task) -> dict[str, Any]:
    summary = summarize_task(task)
    return TaskMutationOutput(task_id=summary.id, **summary.model_dump()).model_dump(mode="json")


async def load_task(context: CapabilityContext, task_id: str) -> Task:
    task = await tasks_service.get_task(context.db, context.user_id, task_id)
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


# The task columns a write cannot restore, declared once. The restorable set is
# derived from the model by ``snapshot_touched`` / ``restore_input_model``, so a
# new column is restored without editing a tuple.
TASK_NON_RESTORABLE = frozenset(
    {
        "reference_number",
        "source_id",
        "goal_id",
        "series_id",
        "ai_reasoning",
        "effort_level",
        "effort_category",
    }
)


# Actions with no task state to capture here: create/delete have a different
# inverse capability (delete / restore_deleted), and comment writes no column.
NON_UNDOABLE_TASK_ACTIONS = frozenset({"create", "delete", "comment"})


def series_touched(action: str, payload: Mapping[str, Any] | None) -> frozenset[str]:
    """The anchor columns an update action will rewrite for ``payload``.

    A ``repeat`` payload rewrites the rule (or, with null, only the end marker);
    a template field on an open occurrence propagates to the anchor. Anything
    else leaves the internal series untouched, so its undo is the plain row
    restore.
    """
    if action != "update":
        return frozenset()
    present = set(payload or {})
    touched = set(present & OCCURRENCE_TEMPLATE_FIELDS)
    if "repeat" in present:
        touched |= SERIES_RULE_FIELDS
    return frozenset(touched)


def series_undo_params(series: TaskSeries, touched: frozenset[str]) -> dict[str, Any]:
    """JSON-safe snapshot of the anchor columns a write is about to change."""
    return snapshot_touched(series, touched)


@dataclass(frozen=True)
class TaskWriteRule:
    """What one task action writes, and therefore what its undo restores.

    ``fields`` are the restorable columns the action always writes.
    ``payload_fields`` are payload keys that are themselves written columns (an
    update writes exactly the fields the caller sent). ``extras`` maps a present
    payload key to the additional columns it implicitly rewrites.
    """

    action: str
    fields: frozenset[str] = frozenset()
    payload_fields: frozenset[str] = frozenset()
    extras: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def touched(self, payload: Mapping[str, Any] | None = None) -> frozenset[str]:
        """The restorable columns this action sets for ``payload``."""
        present = set(payload or {})
        touched = set(self.fields)
        touched |= present & self.payload_fields
        for key, extra in self.extras.items():
            if key in present:
                touched |= extra
        return frozenset(touched)


TASK_WRITE_RULES: Mapping[str, TaskWriteRule] = MappingProxyType(
    {
        "update": TaskWriteRule(
            action="update",
            payload_fields=frozenset(
                {
                    "title",
                    "description",
                    "priority",
                    "life_area",
                    "due_date",
                    "estimated_minutes",
                }
            ),
            # Changing priority re-ranks the task within its new band; sending a
            # status runs the transition rule, which may rewrite the stamps.
            extras={
                "priority": frozenset({"sort_rank"}),
                "status": frozenset({"completed_at", "auto_skipped_at"}),
            },
        ),
        "schedule": TaskWriteRule(
            action="schedule",
            # Reopening a done/skipped row clears the stamps the status rule owns.
            fields=frozenset(
                {"status", "scheduled_date", "scheduled_time", "completed_at", "auto_skipped_at"}
            ),
        ),
        "complete": TaskWriteRule(
            # ``auto_skipped_at`` joins the restorable set: undoing a late
            # completion of a Missed occurrence puts the provenance mark back.
            action="complete",
            fields=frozenset({"status", "completed_at", "auto_skipped_at"}),
        ),
        "skip": TaskWriteRule(
            action="skip", fields=frozenset({"status", "completed_at", "auto_skipped_at"})
        ),
        "start": TaskWriteRule(
            action="start", fields=frozenset({"status", "completed_at", "auto_skipped_at"})
        ),
        "defer": TaskWriteRule(
            action="defer",
            fields=frozenset(
                {
                    "status",
                    "scheduled_date",
                    "scheduled_time",
                    "deferred_count",
                    "completed_at",
                    "auto_skipped_at",
                }
            ),
        ),
        "reorder": TaskWriteRule(
            action="reorder",
            fields=frozenset({"priority", "sort_rank"}),
        ),
    }
)


def _rule_for(action: str) -> TaskWriteRule:
    rule = TASK_WRITE_RULES.get(action)
    if rule is None:
        raise ValueError(f"{action!r} is not an undoable task write")
    return rule


def task_undo_params(
    action: str, task: Task, payload: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """The ``tasks.restore`` params capturing the state ``action`` overwrites.

    Also the bulk seam: a bulk write captures one of these per matched task
    before applying the same action to the whole set.
    """
    params = snapshot_touched(task, _rule_for(action).touched(payload))
    params["task_id"] = task.id
    return params


async def task_write(
    context: CapabilityContext,
    action: str,
    *,
    task_id: str,
    payload: dict | None = None,
) -> CapabilityResult:
    """Apply one undoable task action and return its output plus an undo.

    Loads the owned task (raising ``LookupError`` for a 404), snapshots the
    columns the action writes, dispatches through ``apply_task_action``,
    reloads, and returns a ``TaskMutationOutput``-shaped result whose
    ``UndoSpec`` restores the captured state through ``tasks.restore`` (or the
    series-aware inverses for an open occurrence update).
    """
    payload = payload or {}
    task = await load_task(context, task_id)
    # A from-now edit or a rule/stop gesture also rewrites the internal anchor,
    # so its undo is a composite (row + anchor) or an anchor-only snapshot. A
    # resolved row never touches the anchor, and keeps the plain row restore.
    anchor_touched: frozenset[str] = frozenset()
    series: TaskSeries | None = None
    anchor_undo: dict[str, Any] | None = None
    if tasks_service.is_open_occurrence(task):
        anchor_touched = series_touched(action, payload)
        if anchor_touched:
            series = await tasks_service.get_owned_series(
                context.db, context.user_id, task.series_id
            )
            anchor_undo = series_undo_params(series, anchor_touched)
    undo = task_undo_params(action, task, payload)
    await apply_task_action(
        context.db,
        context.user_id,
        action=action,
        target_task_id=task_id,
        payload=payload,
        record_audit=False,
    )
    updated = await load_task(context, task_id)
    output = task_output(updated)
    if series is not None and anchor_undo is not None:
        row_fields = {key: value for key, value in undo.items() if key != "task_id"}
        if row_fields:
            return CapabilityResult(
                output=output,
                undo=UndoSpec(
                    "tasks.restore_occurrence",
                    {**undo, "series_id": series.id, "series": anchor_undo},
                ),
            )
        return CapabilityResult(
            output=output,
            undo=UndoSpec("tasks.restore_series", {"series_id": series.id, **anchor_undo}),
        )
    return CapabilityResult(output=output, undo=UndoSpec("tasks.restore", undo))
