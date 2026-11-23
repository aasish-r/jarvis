import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import partial

from pydantic import ValidationError
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.enrich import is_low_quality_meal_extraction
from app.ai.extraction_items import validate_item
from app.ai.extraction_pipeline import reparse_item
from app.ai.goal_nudge_composer import GoalNudgeComposer
from app.ai.llm import get_llm_client
from app.ai.schemas import ExtractedItem, TaskAction
from app.ai.task_similarity import SimilarTaskSummary
from app.config import settings
from app.core.cross_domain_reads import (
    PhysicalFitnessLog,
    WeightLog,
    estimate_calories,
    upsert_weight,
)
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.recurrence import cadence_label
from app.core.time import to_naive_utc
from app.core.time import today as user_today
from app.domains.coaching import service as coaching_service
from app.domains.coaching.delivery_models import record_delivery_event
from app.domains.coaching.signals import TASK_OVERDUE_SIGNAL_KIND
from app.domains.conversation import service as conversation_service
from app.domains.goals.models import Goal, GoalProgress
from app.domains.goals.service import list_goals
from app.domains.health.journal import (
    HEALTH_SUGGESTION_DOMAINS,
    materialize_health_extracted_item,
    validate_health_extracted_item,
)
from app.domains.learnings.models import Learning
from app.domains.settings.push import Initiation, allows_initiation
from app.domains.settings.service import get_or_create as get_user_settings
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions import finance_renewal, finance_review, statement_unlock
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.schemas import SuggestionFieldsEdit
from app.domains.tasks import creation
from app.domains.tasks.models import Task
from app.domains.tasks.quota import CADENCE_QUOTA, quota_label
from app.domains.tasks.recurrence import (
    anchored_rule_from_repeat,
    parse_repeat,
    quota_fields_from_repeat,
)
from app.domains.tasks.schemas import TaskCreate, TaskUpdate

logger = logging.getLogger(__name__)

AUTO_MATERIALIZE_CONFIDENCE = 0.70

#: An answered goal nudge silences that goal's nudge for this long. The nudge is
#: a question ("keep it active or park it?"); re-asking on the very next
#: generation run would ignore the answer, so approved *and* dismissed nudges
#: get the same quiet window. 14 days matches the default slippage window
#: (``settings.goal_slippage_window_days``) — long enough to be an answer, short
#: enough that a genuinely slipping goal is raised again.
GOAL_NUDGE_COOLDOWN_DAYS = 14

# Types retired from the product. A pending row can only exist in a database
# that has not run the retirement migration; reads hide it rather than render a
# dead affordance, and the migration dismisses it. ``finance_statement_password``
# (#537) was replaced by ``statement_unlock`` (#543): an old pending row is hidden.
RETIRED_SUGGESTION_TYPES: tuple[str, ...] = (
    "coaching_candidate",
    "finance_statement_password",  # pragma: allowlist secret
)

#: Approving a goal nudge is the "keep it active" answer for both generated
#: variants: ``activate`` (inactive goal) and ``park_or_keep`` (slipping active
#: goal). Parking is not a goal status and is not implemented by approving.
_GOAL_NUDGE_APPROVE_ACTIONS = frozenset({"activate", "park_or_keep"})


@dataclass(frozen=True)
class MaterializationOutcome:
    saved: bool = False
    suggestion: Suggestion | None = None
    record: object | None = None
    record_summary: dict[str, str | None] | None = None


async def list_pending(db: AsyncSession, user_id: str) -> list[Suggestion]:
    """The bell's pending list, in canonical order (#179).

    Coaching items lead (check-back > candidate > offer), everything else keeps
    today's newest-first order; expired coaching items are hidden rather than
    shown stale. Reads stay read-only — the eventual sweep belongs to #183.
    """
    result = await db.execute(
        select(Suggestion, Goal.name.label("goal_name"))
        .outerjoin(Goal, Goal.id == Suggestion.goal_id)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.status == "pending",
            Suggestion.type.not_in(RETIRED_SUGGESTION_TYPES),
        )
        .order_by(Suggestion.created_at.desc())
    )
    suggestions = []
    for suggestion, goal_name in result.all():
        suggestion.goal_name = goal_name
        suggestions.append(suggestion)
    on = await user_today(db, user_id)
    fresh = [
        suggestion
        for suggestion in suggestions
        if not coaching_suggestions.is_expired(suggestion, on)
    ]
    # A task resolved elsewhere (the conversation, another device, the day
    # loop) must not keep asking: the check-back is only live while its task
    # is open. Suggestions may read the tasks domain; the edge is one-way.
    fresh = await _without_resolved_check_backs(db, user_id, fresh)
    ordered = coaching_suggestions.sort_bell_order(fresh)
    await _attach_learning_titles(db, user_id, ordered)
    logger.debug("Listed pending suggestions user=%s count=%d", user_id, len(ordered))
    return ordered


async def _without_resolved_check_backs(
    db: AsyncSession, user_id: str, suggestions: list[Suggestion]
) -> list[Suggestion]:
    """Drop check-backs whose task is no longer open (done, skipped or deleted)."""
    ids = [
        str((suggestion.parsed_data or {}).get("task_id"))
        for suggestion in suggestions
        if suggestion.type == coaching_suggestions.COACHING_CHECK_BACK
        and (suggestion.parsed_data or {}).get("task_id")
    ]
    if not ids:
        return suggestions
    open_ids = set(
        (
            await db.execute(
                select(Task.id).where(
                    Task.user_id == user_id,
                    Task.id.in_(ids),
                    Task.deleted_at.is_(None),
                    Task.status.not_in(coaching_suggestions.CHECK_BACK_EXCLUDED_TASK_STATUSES),
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        suggestion
        for suggestion in suggestions
        if suggestion.type != coaching_suggestions.COACHING_CHECK_BACK
        or str((suggestion.parsed_data or {}).get("task_id")) in open_ids
    ]


async def _attach_learning_titles(
    db: AsyncSession, user_id: str, suggestions: list[Suggestion]
) -> None:
    """Attach the title of the learning a ``learning_evidence`` row references.

    The stored ``parsed_data`` carries only ``learning_id`` (the prompt hands the
    model ids, not titles), so the review surface would otherwise render a uuid.
    The lesson's *current* title is read on the way out, so a rename or archive
    shows up on the next read instead of being frozen into the row.
    """
    evidence = [suggestion for suggestion in suggestions if suggestion.type == "learning_evidence"]
    if not evidence:
        return
    learning_ids: set[str] = set()
    for suggestion in evidence:
        learning_id = (suggestion.parsed_data or {}).get("learning_id")
        if isinstance(learning_id, str) and learning_id:
            learning_ids.add(learning_id)
    if not learning_ids:
        return
    rows = await db.execute(
        select(Learning.id, Learning.title).where(
            Learning.user_id == user_id, Learning.id.in_(learning_ids)
        )
    )
    titles = dict(rows.all())
    for suggestion in evidence:
        learning_id = (suggestion.parsed_data or {}).get("learning_id")
        if isinstance(learning_id, str) and learning_id in titles:
            suggestion.learning_title = titles[learning_id]


async def list_pending_planning(
    db: AsyncSession, user_id: str, journal_date: date
) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion)
        .join(InputSource, Suggestion.input_source_id == InputSource.id)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.status == "pending",
            Suggestion.type.in_(("task_update", "tomorrow_candidate")),
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == journal_date,
        )
        .order_by(Suggestion.created_at.asc())
    )
    return list(result.scalars().all())


async def count_pending(db: AsyncSession, user_id: str) -> int:
    suggestions = await list_pending(db, user_id)
    return len(suggestions)


async def get_suggestion(db: AsyncSession, user_id: str, suggestion_id: str) -> Suggestion | None:
    result = await db.execute(
        select(Suggestion).where(Suggestion.id == suggestion_id, Suggestion.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_suggestion_with_goal(
    db: AsyncSession, user_id: str, suggestion_id: str
) -> Suggestion | None:
    """Load one owned suggestion with the same reference names the bell list carries.

    The review Pane renders a self-contained snapshot (there is no per-id
    suggestion read), so the one suggestion a seed route or write Capability
    loads carries its goal name and learning title the way ``list_pending``
    attaches them.
    """
    result = await db.execute(
        select(Suggestion, Goal.name.label("goal_name"))
        .outerjoin(Goal, Goal.id == Suggestion.goal_id)
        .where(Suggestion.id == suggestion_id, Suggestion.user_id == user_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    suggestion, goal_name = row
    suggestion.goal_name = goal_name
    await _attach_learning_titles(db, user_id, [suggestion])
    return suggestion


async def create_suggestion(db: AsyncSession, user_id: str, data: dict) -> Suggestion:
    if data.get("type") == "goal_progress" and not data.get("goal_id"):
        logger.info(
            "Demoting orphan goal_progress to event user=%s body=%r",
            user_id,
            (data.get("body_text") or "")[:80],
        )
        data = {**data, "type": "event"}
        parsed = dict(data.get("parsed_data") or {})
        parsed.setdefault("event_type", "reflection")
        parsed.setdefault("category", "goal_progress")
        data["parsed_data"] = parsed
    suggestion = Suggestion(user_id=user_id, **data)
    db.add(suggestion)
    await db.flush()
    write_effect(EffectResource.suggestions)
    logger.info("Suggestion created id=%s type=%s user=%s", suggestion.id, suggestion.type, user_id)

    return suggestion


async def update_suggestion(db: AsyncSession, suggestion: Suggestion, data: dict) -> Suggestion:
    for key, value in data.items():
        setattr(suggestion, key, value)
    await db.flush()
    write_effect(EffectResource.suggestions)
    await db.refresh(suggestion)
    return suggestion


#: The `parsed_data` keys a staged suggestion may be edited through, one vocabulary
#: shared by the Pane's field edit and the Assistant's `suggestions.update`.
_EDITABLE_TASK_FIELDS: frozenset[str] = frozenset(SuggestionFieldsEdit.model_fields)


def _json_field_value(field: str, value: object) -> object:
    """Convert an edit value into the JSON-native shape ``parsed_data`` stores.

    ``parsed_data`` is a JSON column read by the materializer's string parsers, so
    dates/times stay strings and the repeat rule is a plain dict; anything JSON
    cannot hold would otherwise land in the column and break approve.
    """
    if value is None:
        return None
    if field in ("due_date", "scheduled_date") and isinstance(value, date):
        if isinstance(value, datetime):
            return value.date().isoformat()
        return value.isoformat()
    if field == "scheduled_time":
        if isinstance(value, time):
            return value.strftime("%H:%M")
        return value
    if field == "repeat":
        # Store the canonical rule, never a partial wire guess: defaults (interval
        # etc.) explicit, so a later read can label it without local inference.
        return parse_repeat(value).model_dump(mode="json")
    return value


def _merged_parsed_data(parsed: dict, patch: dict) -> dict:
    """Merge an edit patch into ``parsed_data``: set values, explicit null clears."""
    merged = dict(parsed)
    for field, value in patch.items():
        if field not in _EDITABLE_TASK_FIELDS:
            raise ValueError(f"'{field}' is not an editable suggestion field")
        converted = _json_field_value(field, value)
        if converted is None:
            merged.pop(field, None)
        else:
            merged[field] = converted
    return merged


def _validate_edited_task_fields(merged: dict, body_text: str) -> None:
    """The shared typed gate for an edited task suggestion.

    Same ``TaskCreate`` the materializer validates against. A changed repeat rule
    is validated by :func:`_repeat_label_for` (which the caller runs first), so a
    bad rule fails here-adjacent instead of surfacing as a 400 on approve.
    """
    TaskCreate.model_validate(
        _schema_data(TaskCreate, merged, title=merged.get("title") or body_text)
    )


def _repeat_label_for(repeat: dict, *, today: date) -> str:
    """Validate one written repeat rule and return the server's human label.

    The label is stored on ``parsed_data`` next to the rule so the review Pane
    (and the bell card) render the server's wording instead of re-deriving it;
    rewording it here is the one edit every rule write goes through.
    """
    parsed_repeat = parse_repeat(repeat)
    if parsed_repeat.cadence == CADENCE_QUOTA:
        period, target_count = quota_fields_from_repeat(parsed_repeat)
        return quota_label(target_count or 1, period)
    rule, _first = anchored_rule_from_repeat(parsed_repeat, today=today)
    return cadence_label(rule)


def _apply_repeat_write(merged: dict, *, today: date) -> dict:
    """Canonicalise a written repeat rule and stamp its human label."""
    repeat = merged.get("repeat")
    if repeat is None:
        merged.pop("repeat_label", None)
        return merged
    merged["repeat"] = parse_repeat(repeat).model_dump(mode="json")
    merged["repeat_label"] = _repeat_label_for(merged["repeat"], today=today)
    return merged


async def update_task_suggestion_fields(
    db: AsyncSession, user_id: str, suggestion_id: str, patch: dict
) -> Suggestion:
    """Edit a pending ``task`` suggestion's ``parsed_data`` through one write seam.

    Shared by ``PATCH /api/suggestions/{id}/fields`` and the Assistant's
    ``suggestions.update`` Capability, so a Pane edit and a chat edit cannot
    diverge. Task-type only: the task-shaped fields are the ones this row will
    materialize; every other suggestion type has its own editor or an LLM reparse.
    """
    suggestion = await get_suggestion(db, user_id, suggestion_id)
    if suggestion is None:
        raise LookupError("Suggestion not found")
    if suggestion.type != "task":
        raise ValueError("Only task suggestions can be edited field by field.")
    if suggestion.status != "pending":
        raise ValueError(f"Suggestion is already {suggestion.status}.")
    if not patch:
        raise ValueError("No fields to update")
    merged = _merged_parsed_data(suggestion.parsed_data or {}, patch)
    if "repeat" in patch:
        merged = _apply_repeat_write(merged, today=await user_today(db, user_id))
    _validate_edited_task_fields(merged, suggestion.body_text)
    return await update_suggestion(db, suggestion, {"parsed_data": merged})


async def restore_suggestion(
    db: AsyncSession,
    suggestion: Suggestion,
    *,
    snapshot: dict | None = None,
    reopen: bool = False,
) -> bool:
    """Put a suggestion back so the Conversation's Undo affordance can work.

    Two shapes share this one hidden Capability: ``reopen`` re-pends a dismissed
    row (undo of ``suggestions.dismiss``), and ``snapshot`` restores the columns an
    edit replaced (undo of ``suggestions.update``). Deliberately lenient: once the
    suggestion has been approved/dismissed it may be impossible to restore, and an
    undo must be a quiet no-op rather than a failed request. Returns whether
    anything was written.
    """
    snapshot = snapshot or {}
    changed = False
    if reopen and suggestion.status == "dismissed":
        suggestion.status = "pending"
        suggestion.resolved_at = None
        changed = True
    if suggestion.status != "pending":
        return False
    for field in ("body_text", "parsed_data", "goal_id"):
        if field in snapshot and getattr(suggestion, field) != snapshot[field]:
            setattr(suggestion, field, snapshot[field])
            changed = True
    if not changed:
        return False
    await db.flush()
    write_effect(EffectResource.suggestions)
    await db.refresh(suggestion)
    return True


async def reparse_suggestion(db: AsyncSession, suggestion: Suggestion, new_body: str) -> Suggestion:
    if suggestion.type in {"physical_health_issue", "mental_health_issue"}:
        raise ValueError("Health suggestions require structured confirmation")
    logger.info("Reparse suggestion id=%s user=%s", suggestion.id, suggestion.user_id)
    llm = get_llm_client(settings.extraction_model)

    goals = await list_goals(db, suggestion.user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    result = await reparse_item(
        db,
        suggestion.user_id,
        new_body,
        goals=goals_context,
        today=await user_today(db, suggestion.user_id),
        llm=llm,
    )

    suggestion.body_text = result.body_text
    suggestion.type = result.type
    suggestion.parsed_data = result.parsed_data
    suggestion.goal_id = result.goal_id
    await db.flush()
    write_effect(EffectResource.suggestions)
    logger.info("Reparse complete id=%s new_type=%s", suggestion.id, suggestion.type)
    await db.refresh(suggestion)
    return suggestion


async def dismiss_suggestion(db: AsyncSession, suggestion: Suggestion) -> None:
    was_pending = suggestion.status == "pending"
    logger.info("Suggestion dismissed id=%s user=%s", suggestion.id, suggestion.user_id)
    suggestion.status = "dismissed"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.suggestions)
    if was_pending and suggestion.type == coaching_suggestions.COACHING_CHECK_BACK:
        await _ignore_check_back(db, suggestion)


async def _ignore_check_back(db: AsyncSession, suggestion: Suggestion) -> None:
    """A dismissed check-back is an ignore (#183), not a resolution.

    It is instrumented and fed to the signal framework so the coach uses the
    channel *less*: the next raise loses its priority, and the second ignore
    suppresses the item for 30 days. A task that is already resolved is not an
    ignore — dismissing its leftover bell row costs the coach nothing.
    """
    from app.domains.suggestions.check_backs import task_overdue_signal
    from app.domains.tasks.service import get_task

    task_id = str((suggestion.parsed_data or {}).get("task_id") or "")
    if not task_id:
        return
    task = await get_task(db, suggestion.user_id, task_id)
    if (
        task is None
        or task.deleted_at is not None
        or task.status in coaching_suggestions.CHECK_BACK_EXCLUDED_TASK_STATUSES
    ):
        return
    await record_delivery_event(
        db,
        suggestion.user_id,
        kind=TASK_OVERDUE_SIGNAL_KIND,
        event="ignored",
        ref_type="task",
        ref_id=task.id,
    )
    await coaching_service.record_signal_outcome(
        db, suggestion.user_id, task_overdue_signal(task), "ignored"
    )


async def dismiss_by_input_source(db: AsyncSession, user_id: str, input_source_id: str) -> int:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.input_source_id == input_source_id,
            Suggestion.status == "pending",
        )
    )
    suggestions = list(result.scalars().all())
    for s in suggestions:
        s.status = "dismissed"
        s.resolved_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.suggestions)
    logger.info(
        "Dismissed %d suggestions for input_source=%s user=%s",
        len(suggestions),
        input_source_id,
        user_id,
    )
    return len(suggestions)


async def list_by_input_source(
    db: AsyncSession, user_id: str, input_source_id: str
) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.input_source_id == input_source_id,
        )
    )
    return list(result.scalars().all())


def _parse_time(val: str | None) -> time | None:
    if not val:
        return None
    try:
        parts = val.split(":")
        return time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError:
        return None


async def _resolve_suggestion_log_date(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> date:
    parsed = suggestion.parsed_data or {}
    parsed_date = _parse_date(parsed.get("date"))
    if parsed_date is not None:
        return parsed_date
    if suggestion.input_source_id:
        source_date = (
            await db.execute(
                select(InputSource.date).where(
                    InputSource.id == suggestion.input_source_id,
                    InputSource.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if source_date is not None:
            return source_date
    return await user_today(db, user_id)


@dataclass(frozen=True)
class MaterializeResult:
    """Normalized result of running one suggestion-type materializer.

    ``record`` is the created ORM row (or ``None`` for types that only mutate
    existing state, and for a repeating create whose first occurrence is in the
    future: no row is invented). ``record_id`` is reported in ``record_summary``
    even when there is no new row. ``extra`` carries the approve payload fields
    for a write whose identity is richer than a row id (a created task series'
    repeat label and first occurrence). ``ok`` is False when a type could not be
    applied. ``duplicates`` is non-empty when the shared task-creation service
    refused the write because the user already has a same-intent task; the caller
    stages the item for review instead (the bell is the review surface, ADR-0039).
    """

    record: object | None = None
    record_id: str | None = None
    ok: bool = True
    duplicates: tuple[SimilarTaskSummary, ...] = ()
    extra: dict[str, object] | None = None


def _created(record: object) -> MaterializeResult:
    return MaterializeResult(record=record)


async def _materialize_task(
    db: AsyncSession, user_id: str, suggestion: Suggestion, *, approved: bool = False
) -> MaterializeResult:
    """Materialize a ``task`` suggestion through the one task-creation service.

    ``approved`` is the user's explicit yes (approving the staged row); an
    extracted item that auto-materializes has not been approved, so it still
    asks the shared duplicate question. A match returns the duplicates instead
    of writing; the staging seam turns that into a pending bell row. An extracted
    *completion* the board already records writes nothing at all (the creation
    service reports ``already_recorded``): there is no bell row to review, because
    the user already crossed the task off.
    """
    from app.domains.tasks.service import get_task

    parsed = suggestion.parsed_data or {}
    scheduled_date = _parse_date(parsed.get("scheduled_date"))
    scheduled_time = _parse_time(parsed.get("scheduled_time")) if scheduled_date else None
    data = {
        "source_id": suggestion.input_source_id,
        "goal_id": parsed.get("goal_id") or suggestion.goal_id,
        "title": parsed.get("title") or suggestion.body_text,
        "description": parsed.get("description"),
        "priority": parsed.get("priority", 3),
        "due_date": _parse_date(parsed.get("due_date")),
        "scheduled_date": scheduled_date,
        "scheduled_time": scheduled_time,
        "ai_reasoning": parsed.get("ai_reasoning"),
        "estimated_minutes": parsed.get("estimated_minutes"),
        "effort_level": parsed.get("effort_level"),
        "effort_category": parsed.get("effort_category"),
    }
    # The creation service's dispatch owns the status default and the done-stamp;
    # only a parsed ``done`` is passed explicitly.
    if parsed.get("status") == "done":
        data["status"] = "done"
    # A repeat rule rides parsed_data only when the review surface (Pane field
    # edit or a chat edit) put it there, and only the user's approval may act on
    # it: extraction auto-materialization still ignores a stray parsed ``repeat``
    # (#248) so an unapproved item can never silently create a series. Approving
    # is the user's yes, and the recurring create may answer with no task row at
    # all (a future first date, or a quota), so the result is handled by identity
    # below rather than assumed to be a task.
    repeat = parsed.get("repeat")
    if repeat is not None and approved:
        data["repeat"] = repeat
    created = await creation.create_task_request(
        db,
        user_id,
        payload=data,
        source=(
            creation.TaskCreationSource.approval
            if approved
            else creation.TaskCreationSource.extraction
        ),
    )
    if created.duplicates:
        return MaterializeResult(ok=False, duplicates=created.duplicates)
    if created.already_recorded:
        # The extracted completion matches a task the user crossed off earlier
        # the same day: that row is the record, and a second done task would make
        # the board show the same win twice. Nothing to create, nothing to review.
        recorded_id = created.completed_match.id if created.completed_match else "?"
        logger.info(
            "Extracted completion already recorded id=%s user=%s title=%.80s",
            recorded_id,
            user_id,
            data["title"],
        )
        return MaterializeResult()
    detail = created.detail or {}
    task_id = detail.get("task_id")
    if task_id is None:
        # No row was invented: report the created series' identity (and, for the
        # UI, its repeat label / first occurrence / quota span) so approve can say
        # what happened instead of claiming a task was created.
        return MaterializeResult(
            record_id=str(detail["series_id"]),
            extra={
                key: detail[key]
                for key in (
                    "series_id",
                    "repeat_label",
                    "first_occurrence_date",
                    "period_start",
                    "period_end",
                    "target_count",
                )
                if key in detail
            },
        )
    return _created(await get_task(db, user_id, str(task_id)))


async def _materialize_fitness(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> PhysicalFitnessLog:
    """Direct ORM: ``create_fitness_log`` cannot express user-declared kcal."""
    parsed = suggestion.parsed_data or {}
    record = PhysicalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=await _resolve_suggestion_log_date(db, user_id, suggestion),
        log_type=parsed.get("log_type", "workout"),
        exercise_name=parsed.get("exercise_name"),
        duration_minutes=parsed.get("duration_minutes"),
        value=parsed.get("value"),
        unit=parsed.get("unit"),
        is_milestone=parsed.get("is_milestone", False),
        notes=parsed.get("notes"),
        status="confirmed",
    )

    user_kcal = parsed.get("calories_burned_user_declared")
    if user_kcal is not None:
        record.calories_burned = float(user_kcal)
        record.met_value = None
        record.calorie_source = "user_declared"
    else:
        cals, meta = await estimate_calories(db, user_id, record)
        record.calories_burned = cals
        record.met_value = meta.get("met")
        record.calorie_source = meta.get("source")

    db.add(record)
    write_effect(EffectResource.fitness)
    return record


async def _materialize_workout(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    return _created(await _materialize_fitness(db, user_id, suggestion))


async def _materialize_meal(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.nutrition.service import confirm_meal_with_ingredients

    parsed = suggestion.parsed_data or {}
    record = await confirm_meal_with_ingredients(
        db,
        user_id,
        parsed,
        source_id=suggestion.input_source_id,
        log_date=await _resolve_suggestion_log_date(db, user_id, suggestion),
    )
    return _created(record)


async def _materialize_meal_skip(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    """Materialize a `meal_skip` extraction into a confirmed skipped NutritionLog.

    Belt-and-braces: extraction quality gate in inbound.py drops malformed
    skips before they reach here, but we still validate meal_type defensively.
    """
    from app.domains.nutrition.service import MAIN_MEAL_TYPES, create_skip

    parsed = suggestion.parsed_data or {}
    log_date = _parse_date(parsed.get("date")) or await _resolve_suggestion_log_date(
        db, user_id, suggestion
    )
    meal_type = (parsed.get("meal_type") or "").strip()
    if meal_type not in MAIN_MEAL_TYPES:
        raise ValueError(f"Invalid meal_type for skip: {meal_type!r}")
    record = await create_skip(
        db, user_id, log_date, meal_type, source_id=suggestion.input_source_id
    )
    return _created(record)


async def _materialize_weight(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    parsed = suggestion.parsed_data or {}
    log_date = _parse_date(parsed.get("date")) or await _resolve_suggestion_log_date(
        db, user_id, suggestion
    )
    source_type = await db.scalar(
        select(InputSource.type).where(
            InputSource.id == suggestion.input_source_id,
            InputSource.user_id == user_id,
        )
    )
    if source_type == "journal":
        existing = await db.scalar(
            select(WeightLog).where(
                WeightLog.user_id == user_id,
                WeightLog.date == log_date,
                WeightLog.status == "confirmed",
            )
        )
        if existing is not None and existing.source_id != suggestion.input_source_id:
            return _created(existing)
    record = await upsert_weight(
        db,
        user_id,
        parsed["weight_kg"],
        log_date,
        notes=parsed.get("notes"),
        source_id=suggestion.input_source_id,
    )
    return _created(record)


async def _materialize_fitness_milestone(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.events.service import create_event

    parsed = suggestion.parsed_data or {}
    data = {
        "source_id": suggestion.input_source_id,
        "date": _parse_date(parsed.get("date")) or await user_today(db, user_id),
        "event_type": "fitness_milestone",
        "category": parsed.get("category"),
        "title": parsed.get("title") or suggestion.body_text,
        "data": {"notes": parsed.get("notes")},
        "status": "confirmed",
    }
    return _created(await create_event(db, user_id, data))


async def _materialize_sleep(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.sleep.service import create_sleep_log

    parsed = suggestion.parsed_data or {}
    data = {
        "source_id": suggestion.input_source_id,
        "date": await user_today(db, user_id),
        "bed_time": _parse_time(parsed.get("bed_time")),
        "wake_time": _parse_time(parsed.get("wake_time")),
        "quality_score": parsed.get("quality_score"),
        "nap_minutes": parsed.get("nap_minutes"),
        "notes": parsed.get("notes"),
        "status": "confirmed",
    }
    return _created(await create_sleep_log(db, user_id, data))


async def _materialize_mental(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.mental.service import create_mental_log

    parsed = suggestion.parsed_data or {}
    data = {
        "source_id": suggestion.input_source_id,
        "date": await user_today(db, user_id),
        "session_type": parsed.get("session_type") or "mood",
        "duration_minutes": parsed.get("duration_minutes"),
        "mood_score": parsed.get("mood_score"),
        "energy_level": parsed.get("energy_level"),
        "distraction_count": parsed.get("distraction_count"),
        "flow_state": parsed.get("flow_state"),
        "emotional_notes": parsed.get("emotional_notes"),
        "status": "confirmed",
    }
    return _created(await create_mental_log(db, user_id, data))


async def _materialize_event(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.events.service import create_event

    parsed = suggestion.parsed_data or {}
    data = {
        "source_id": suggestion.input_source_id,
        "date": await user_today(db, user_id),
        "event_type": parsed.get("event_type", "general"),
        "category": parsed.get("category"),
        "title": suggestion.body_text,
        "data": parsed.get("data", {}),
        "status": "confirmed",
    }
    return _created(await create_event(db, user_id, data))


async def _materialize_goal_progress(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.events.service import create_event
    from app.domains.goals.progress_service import create_progress

    parsed = suggestion.parsed_data or {}
    if not suggestion.goal_id:
        data = {
            "source_id": suggestion.input_source_id,
            "date": await user_today(db, user_id),
            "event_type": "reflection",
            "category": "goal_progress",
            "title": suggestion.body_text,
            "data": parsed,
            "status": "confirmed",
        }
        return _created(await create_event(db, user_id, data))
    data = {
        "source_id": suggestion.input_source_id,
        "note": parsed.get("note", suggestion.body_text),
        "sentiment": parsed.get("sentiment", 3),
        "date": await _resolve_suggestion_log_date(db, user_id, suggestion),
        "status": "confirmed",
    }
    return _created(await create_progress(db, user_id, suggestion.goal_id, data))


async def _materialize_goal_nudge(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    applied = await _apply_goal_nudge(db, user_id, suggestion)
    return MaterializeResult(
        record_id=(suggestion.parsed_data or {}).get("target_goal_id"),
        ok=applied,
    )


async def _materialize_learning(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.learnings.service import materialize_learning_suggestion

    record = await materialize_learning_suggestion(
        db,
        user_id,
        suggestion.parsed_data or {},
        input_source_id=suggestion.input_source_id,
    )
    return _created(record)


async def _materialize_learning_evidence(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.core.models import InputSource
    from app.domains.learnings.service import (
        get_learning,
        materialize_learning_evidence_suggestion,
    )

    parsed = dict(suggestion.parsed_data or {})
    occurred_on = _parse_date(parsed.get("occurred_on"))
    if occurred_on is None:
        fallback_date = await user_today(db, user_id)
        if suggestion.input_source_id:
            result = await db.execute(
                select(InputSource).where(
                    InputSource.id == suggestion.input_source_id,
                    InputSource.user_id == user_id,
                )
            )
            source = result.scalar_one_or_none()
            if source and source.date:
                fallback_date = source.date
        occurred_on = fallback_date
    learning_id = parsed.get("learning_id")
    if not learning_id or not await get_learning(db, user_id, learning_id):
        raise ValueError("Invalid learning_id for learning_evidence")
    parsed["occurred_on"] = occurred_on
    parsed["input_source_id"] = suggestion.input_source_id
    record = await materialize_learning_evidence_suggestion(
        db,
        user_id,
        parsed,
        input_source_id=suggestion.input_source_id,
        fallback_date=occurred_on,
    )
    return _created(record)


async def _materialize_task_action(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    dispatched = await materialize_task_action_high_conf(db, user_id, suggestion)
    return MaterializeResult(
        record_id=(suggestion.parsed_data or {}).get("target_task_id"),
        ok=dispatched,
    )


async def _materialize_task_update(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    from app.domains.tasks.service import get_task, update_task

    parsed = suggestion.parsed_data or {}
    task_id = parsed.get("target_task_id")
    if not task_id:
        raise ValueError("Task update requires a target task")
    task = await get_task(db, user_id, task_id)
    if task is None:
        raise ValueError("Task update target not found")
    allowed = {
        "title",
        "description",
        "priority",
        "due_date",
        "estimated_minutes",
        "effort_category",
    }
    data = {key: parsed[key] for key in allowed if key in parsed}
    data["ai_reasoning"] = suggestion.body_text
    return _created(await update_task(db, task, data))


async def _materialize_tomorrow_candidate(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    """Approval keeps the preference on its Journal suggestion for the planner to read."""
    return MaterializeResult()


async def _materialize_health(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    return _created(await materialize_health_extracted_item(db, user_id, suggestion))


async def _apply_goal_nudge(db: AsyncSession, user_id: str, suggestion: Suggestion) -> bool:
    """Apply the approved half of a goal nudge: keep (or make) the goal active.

    Approving either variant ("activate" for an inactive goal, "park_or_keep"
    for a slipping active one) is the "keep it active" answer: the goal ends up
    ``active`` with no finished stamp. Parking is not a goal status, so it has
    no approve implementation — dismissing the suggestion is the silent
    resolution and leaves the goal untouched.

    Raises ``ValueError`` when the suggestion cannot be applied (unknown
    action, missing/foreign target), so ``approve_suggestion`` never marks a
    no-op approved. Re-applying an already-active goal is idempotent.
    """
    parsed = suggestion.parsed_data or {}
    target_goal_id = parsed.get("target_goal_id")
    action = parsed.get("action")
    if not target_goal_id:
        raise ValueError("Goal nudge requires a target_goal_id")
    if action not in _GOAL_NUDGE_APPROVE_ACTIONS:
        raise ValueError(f"Goal nudge action {action!r} cannot be applied by approving")
    result = await db.execute(
        select(Goal).where(Goal.id == target_goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()
    if not goal:
        raise ValueError("Goal nudge target goal not found")
    changed = goal.status != "active" or goal.finished_at is not None
    goal.status = "active"
    goal.finished_at = None
    if changed:
        write_effect(EffectResource.goals)
    logger.info("Goal nudge kept goal active goal=%s user=%s", goal.id, user_id)
    return True


async def materialize_task_action_high_conf(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> bool:
    """Returns True if dispatched, False if needs disambiguation (caller should stage).

    Threshold: confidence >= AUTO_MATERIALIZE_CONFIDENCE AND a single resolved target task.
    """
    from app.domains.tasks.actions import apply_task_action

    parsed = suggestion.parsed_data or {}
    action = parsed.get("action")
    target = parsed.get("target_task_id")
    confidence = parsed.get("target_confidence", 0.0) or 0.0
    candidates = parsed.get("candidate_task_ids") or []

    if action is None:
        return False

    if confidence >= AUTO_MATERIALIZE_CONFIDENCE and target and len(candidates) <= 1:
        await apply_task_action(
            db,
            user_id,
            action=action,
            target_task_id=target,
            confidence=confidence,
            auto_applied=True,
            payload={
                "body": parsed.get("body"),
                "source": "ai",
                "ai_confidence": confidence,
                "attachment_ids": parsed.get("attachment_ids", []) or [],
                "skip_reason": parsed.get("skip_reason"),
                "defer_until": parsed.get("defer_until"),
                "defer_reason": parsed.get("defer_reason"),
                "schedule_date": parsed.get("schedule_date"),
                "schedule_time": parsed.get("schedule_time"),
            },
        )
        return True
    return False


def _schema_data(schema, parsed: dict, **defaults) -> dict:
    known = {key: value for key, value in parsed.items() if key in schema.model_fields}
    return {**known, **defaults}


def _validate_typed(suggestion: Suggestion, source_date: date) -> None:
    """Validate a staged row against the one typed extraction schema.

    The extraction pipeline and the materializer share :mod:`app.ai.extraction_items`
    (which in turn reuses the capability/domain input models), so the shape an
    item is validated against when the model emits it is the same shape it is
    validated against when the user approves it. Type-specific refinements that
    need DB context (owned task/goal/learning ids, health domains) stay below.
    """
    validate_item(
        suggestion.type,
        suggestion.parsed_data or {},
        suggestion.body_text,
        goal_id=suggestion.goal_id,
        source_date=source_date,
    )


def _validate_task(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_task_action(suggestion: Suggestion, source_date: date) -> None:
    action = TaskAction.model_validate(suggestion.parsed_data or {})
    if not action.target_task_id:
        raise ValueError("target_task_id required for task action")
    if action.action == "schedule" and action.schedule_date is None:
        raise ValueError("schedule_date required for schedule action")
    if action.action == "comment" and not action.body:
        raise ValueError("body required for comment action")


def _validate_workout(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_meal(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_meal_skip(suggestion: Suggestion, source_date: date) -> None:
    from app.domains.nutrition.service import MAIN_MEAL_TYPES

    _validate_typed(suggestion, source_date)
    meal_type = (suggestion.parsed_data or {}).get("meal_type")
    if meal_type not in MAIN_MEAL_TYPES:
        raise ValueError(f"Invalid meal_type for skip: {meal_type!r}")


def _validate_weight(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_sleep(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_mental(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_event(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_fitness_milestone(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_goal_progress(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_goal_nudge(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if parsed.get("action") not in _GOAL_NUDGE_APPROVE_ACTIONS or not parsed.get("target_goal_id"):
        raise ValueError(
            "Goal nudge requires an owned target_goal_id and an activate/park_or_keep action"
        )


def _validate_learning(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_learning_evidence(suggestion: Suggestion, source_date: date) -> None:
    _validate_typed(suggestion, source_date)


def _validate_task_update(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if not parsed.get("target_task_id"):
        raise ValueError("Task update requires a target_task_id")
    TaskUpdate.model_validate(_schema_data(TaskUpdate, parsed))


def _validate_tomorrow_candidate(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if parsed.get("prefer_tomorrow") is not True:
        raise ValueError("Tomorrow candidate requires prefer_tomorrow=true")


def _validate_health(suggestion: Suggestion, source_date: date) -> None:
    validate_health_extracted_item(suggestion, source_date)


# --- Coaching bell items (#179) --------------------------------------------
#
# The three coaching types are Suggestion rows, never notification kinds. A
# candidate's approve creates a task; an offer's approve seeds the planning
# conversation with the coach's own wording; a check-back is opened from the
# bell (the conversation seed route) and is never "approved".


def _validate_coaching_check_back(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if not parsed.get("task_id"):
        raise ValueError("A check-back requires a task_id")
    if not parsed.get("due_at"):
        raise ValueError("A check-back requires the task's due date")


def _validate_coaching_offer(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if not parsed.get("signal_kind"):
        raise ValueError("An offer requires the signal kind it came from")
    if not suggestion.body_text.strip():
        raise ValueError("An offer requires the coach's wording")


async def _materialize_coaching_check_back(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    raise ValueError("A check-back is opened from the bell, not approved")


async def _materialize_finance_review(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    raise ValueError("A Money question is opened from the bell and answered, not approved")


async def _materialize_finance_renewal(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    raise ValueError("A renewal prompt is opened from the bell and answered, not approved")


async def _materialize_statement_unlock(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    raise ValueError("A statement unlock need is answered in the bell, not approved")


def _validate_statement_unlock(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if parsed.get("need") not in ("fact", "password") or not parsed.get("key"):
        raise ValueError("A statement unlock need names what it waits on")


def _validate_finance_renewal(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if not parsed.get("bill_id") or not parsed.get("cycle"):
        raise ValueError("A renewal prompt needs the Bill and the cycle it asks about")


def _validate_finance_review(suggestion: Suggestion, source_date: date) -> None:
    parsed = suggestion.parsed_data or {}
    if not parsed.get("ref_type") or not parsed.get("ref_id"):
        raise ValueError("A Money question needs the row or account it asks about")


async def _materialize_coaching_offer(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> MaterializeResult:
    message = await conversation_service.seed_coaching_message(
        db,
        user_id,
        content=suggestion.body_text,
        seed_kind=suggestion.type,
        seed_id=suggestion.id,
    )
    return MaterializeResult(record=message, record_id=message.id)


@dataclass(frozen=True)
class Materializer:
    """Per-type extraction contract: validation and materialization.

    One instance per suggestion type. ``materialize`` returns a
    :class:`MaterializeResult` and should delegate to the owning domain's
    service instead of constructing ORM rows directly. ``materialize_approved``
    is set only where approving the staged row changes the materialization (the
    ``task`` type: the user's approval is the duplicate question's answer).
    """

    table: str
    validate: Callable[[Suggestion, date], None]
    materialize: Callable[[AsyncSession, str, Suggestion], Awaitable[MaterializeResult]]
    materialize_approved: (
        Callable[[AsyncSession, str, Suggestion], Awaitable[MaterializeResult]] | None
    ) = None


REGISTRY: dict[str, Materializer] = {
    "task": Materializer(
        "tasks",
        _validate_task,
        _materialize_task,
        partial(_materialize_task, approved=True),
    ),
    "task_action": Materializer("task_action", _validate_task_action, _materialize_task_action),
    "workout": Materializer("fitness", _validate_workout, _materialize_workout),
    "meal": Materializer("nutrition", _validate_meal, _materialize_meal),
    "meal_skip": Materializer("nutrition", _validate_meal_skip, _materialize_meal_skip),
    "weight": Materializer("weight", _validate_weight, _materialize_weight),
    "sleep": Materializer("sleep", _validate_sleep, _materialize_sleep),
    "mood": Materializer("mental", _validate_mental, _materialize_mental),
    "mental": Materializer("mental", _validate_mental, _materialize_mental),
    "event": Materializer("events", _validate_event, _materialize_event),
    "fitness_milestone": Materializer(
        "events", _validate_fitness_milestone, _materialize_fitness_milestone
    ),
    "goal_progress": Materializer(
        "goal_progress", _validate_goal_progress, _materialize_goal_progress
    ),
    "goal_nudge": Materializer("goals", _validate_goal_nudge, _materialize_goal_nudge),
    "learning": Materializer("learnings", _validate_learning, _materialize_learning),
    "learning_evidence": Materializer(
        "learning_evidence", _validate_learning_evidence, _materialize_learning_evidence
    ),
    "task_update": Materializer("tasks", _validate_task_update, _materialize_task_update),
    "tomorrow_candidate": Materializer(
        "planner_preference", _validate_tomorrow_candidate, _materialize_tomorrow_candidate
    ),
    "physical_health_issue": Materializer(
        "health_occurrences", _validate_health, _materialize_health
    ),
    "mental_health_issue": Materializer(
        "health_occurrences", _validate_health, _materialize_health
    ),
    coaching_suggestions.COACHING_CHECK_BACK: Materializer(
        "conversation", _validate_coaching_check_back, _materialize_coaching_check_back
    ),
    coaching_suggestions.COACHING_OFFER: Materializer(
        "messages", _validate_coaching_offer, _materialize_coaching_offer
    ),
    finance_review.FINANCE_REVIEW: Materializer(
        "finance_transactions", _validate_finance_review, _materialize_finance_review
    ),
    finance_renewal.FINANCE_RENEWAL: Materializer(
        "finance_bills", _validate_finance_renewal, _materialize_finance_renewal
    ),
    statement_unlock.STATEMENT_UNLOCK: Materializer(
        "finance_accounts",
        _validate_statement_unlock,
        _materialize_statement_unlock,
    ),
}


async def _validate_owned_references(db: AsyncSession, user_id: str, item: ExtractedItem) -> None:
    parsed = item.parsed_data or {}
    goal_ids = {
        goal_id
        for goal_id in (item.goal_id, parsed.get("goal_id"), parsed.get("target_goal_id"))
        if goal_id
    }
    if len(goal_ids) > 1:
        raise ValueError("Conflicting goal references")
    if goal_ids:
        goal_id = next(iter(goal_ids))
        owned_goal_id = await db.scalar(
            select(Goal.id).where(Goal.id == goal_id, Goal.user_id == user_id)
        )
        if owned_goal_id is None:
            raise LookupError("Goal not found")

    task_ids = {
        task_id
        for task_id in [parsed.get("target_task_id"), *(parsed.get("candidate_task_ids") or [])]
        if task_id
    }
    if task_ids:
        owned_task_ids = set(
            (
                await db.scalars(
                    select(Task.id).where(Task.id.in_(task_ids), Task.user_id == user_id)
                )
            ).all()
        )
        if owned_task_ids != task_ids:
            raise LookupError("Task not found")

    learning_id = parsed.get("learning_id")
    if learning_id is not None:
        owned_learning_id = await db.scalar(
            select(Learning.id).where(Learning.id == learning_id, Learning.user_id == user_id)
        )
        if owned_learning_id is None:
            raise LookupError("Learning not found")


async def _dispatch_materializer(
    materializer: Materializer,
    db: AsyncSession,
    user_id: str,
    suggestion: Suggestion,
    *,
    approved: bool = False,
) -> MaterializeResult:
    """Single execution seam shared by extraction and manual approval.

    ``approved`` means the user approved the staged row, so a materializer that
    asks a question with a different answer on approval (the ``task`` duplicate
    check) uses its approved variant.
    """
    materialize = materializer.materialize
    if approved and materializer.materialize_approved is not None:
        materialize = materializer.materialize_approved
    result = await materialize(db, user_id, suggestion)
    if result.record is not None:
        await db.flush()
        if result.record_id is None:
            result = replace(result, record_id=getattr(result.record, "id", None))
    return result


async def _stage_similar_task_duplicate(
    db: AsyncSession,
    user_id: str,
    item: ExtractedItem,
    input_source_id: str,
    duplicates: tuple[SimilarTaskSummary, ...],
) -> Suggestion:
    """Stage an extracted task whose intent the user already has.

    The bell is the review surface (ADR-0039): the item is neither created nor
    silently dropped, and ``parsed_data.similar_task`` names the task it
    duplicates so the card can say so. Same shape as the Journal's cross-day
    duplicate stage.
    """
    match = duplicates[0]
    parsed_data = dict(item.parsed_data or {})
    parsed_data["title"] = parsed_data.get("title") or item.body_text
    parsed_data["similar_task"] = {
        "id": match.id,
        "reference_number": match.reference_number,
        "title": match.title,
        "status": match.status,
    }
    return await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": input_source_id,
            "type": item.type,
            "body_text": item.body_text,
            "parsed_data": parsed_data,
            "goal_id": item.goal_id,
            "confidence": item.confidence,
        },
    )


async def materialize_or_stage_extracted_item(
    db: AsyncSession,
    user_id: str,
    item: ExtractedItem,
    input_source_id: str,
) -> MaterializationOutcome:
    materializer = REGISTRY.get(item.type)
    if materializer is None:
        raise ValueError(f"Unknown extraction type: {item.type}")

    source = (
        await db.execute(
            select(InputSource).where(
                InputSource.id == input_source_id,
                InputSource.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if source is None:
        raise LookupError("Input source not found")
    if item.type in HEALTH_SUGGESTION_DOMAINS and source.type != "journal":
        raise ValueError("Health extraction must come from a journal entry")

    # Staged-only extractions: these never auto-apply, however confident the
    # model was.
    #   * task_update — priority/effort talk about an existing task is the
    #     user's opinion of the task, not a command; the bell asks before the
    #     task changes (#217).
    #   * low-quality meal — a meal whose enrichment left an ingredient
    #     unresolved or a computed ingredient at 0 kcal (e.g. unit conversion
    #     failed) carries a wrong-or-missing total. Restores the 2026-05-17
    #     guard the 2026-09-03 confidence-gate refactor dropped; catches the
    #     2026-09-11 "800g millet curd rice → 240 kcal" misextraction on the
    #     fitness-page capture path.
    if item.type == "task_update" or (
        item.type == "meal" and is_low_quality_meal_extraction(item.parsed_data)
    ):
        suggestion = await create_suggestion(
            db,
            user_id,
            {
                "input_source_id": input_source_id,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data or {},
                "goal_id": item.goal_id,
                "confidence": item.confidence,
            },
        )
        return MaterializationOutcome(suggestion=suggestion)

    materialization_input = Suggestion(
        user_id=user_id,
        input_source_id=input_source_id,
        type=item.type,
        body_text=item.body_text,
        parsed_data=item.parsed_data or {},
        goal_id=item.goal_id,
        confidence=item.confidence,
        status="approved",
    )
    materializer.validate(materialization_input, source.date)
    await _validate_owned_references(db, user_id, item)

    if item.confidence < AUTO_MATERIALIZE_CONFIDENCE:
        suggestion = await create_suggestion(
            db,
            user_id,
            {
                "input_source_id": input_source_id,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data or {},
                "goal_id": item.goal_id,
                "confidence": item.confidence,
            },
        )
        return MaterializationOutcome(suggestion=suggestion)

    result = await _dispatch_materializer(materializer, db, user_id, materialization_input)
    if result.duplicates:
        suggestion = await _stage_similar_task_duplicate(
            db, user_id, item, input_source_id, result.duplicates
        )
        return MaterializationOutcome(suggestion=suggestion)
    if not result.ok:
        if item.type == "task_action":
            raise ValueError("Task action could not be materialized")
        raise ValueError(f"Extraction type {item.type} could not be materialized")

    await db.flush()
    return MaterializationOutcome(
        saved=True,
        record=result.record,
        record_summary={"table": materializer.table, "id": result.record_id},
    )


async def approve_suggestion(db: AsyncSession, suggestion: Suggestion) -> dict:
    materializer = REGISTRY.get(suggestion.type)
    if materializer is None:
        raise ValueError(f"Unknown suggestion type: {suggestion.type}")

    result = await _dispatch_materializer(
        materializer, db, suggestion.user_id, suggestion, approved=True
    )
    if not result.ok and suggestion.type != "task_action":
        # ``task_action`` reports "staged, not auto-dispatched" through the
        # payload's ``dispatched`` flag (it is resolved, just not applied); for
        # every other type ``ok=False`` means nothing happened, so approving
        # would be a lie. Fail before flipping the row.
        raise ValueError(f"Suggestion type {suggestion.type} could not be applied")
    suggestion.status = "approved"
    suggestion.resolved_at = datetime.now(UTC)
    logger.info(
        "Suggestion approved id=%s type=%s table=%s user=%s",
        suggestion.id,
        suggestion.type,
        materializer.table,
        suggestion.user_id,
    )
    await db.flush()
    write_effect(EffectResource.suggestions)
    payload: dict = {
        "table": materializer.table,
        # The id is the created row, exactly as before. A write that creates no
        # row (a future-start or quota repeating create) reports the series
        # identity through the additive ``extra`` keys below instead of
        # pretending an id exists.
        "id": result.record.id if result.record else None,
    }
    if result.extra:
        payload.update(result.extra)
    if suggestion.type == "task_action":
        payload["dispatched"] = result.ok
    return payload


async def bulk_action(db: AsyncSession, user_id: str, actions: list[dict]) -> int:
    processed = 0
    for action_data in actions:
        suggestion = await get_suggestion(db, user_id, action_data["id"])
        if not suggestion or suggestion.status != "pending":
            continue
        if action_data["action"] == "dismiss":
            await dismiss_suggestion(db, suggestion)
            processed += 1
        elif action_data["action"] == "approve":
            try:
                await approve_suggestion(db, suggestion)
            except (ValidationError, ValueError):
                logger.warning(
                    "Skipping invalid suggestion during bulk approve id=%s type=%s user=%s",
                    suggestion.id,
                    suggestion.type,
                    user_id,
                )
                continue
            processed += 1
    logger.info("Bulk action processed=%d user=%s", processed, user_id)
    write_effect(EffectResource.suggestions)
    return processed


async def _goal_nudge_quiet(db: AsyncSession, user_id: str, goal_id: str) -> bool:
    """True while the coach should not nudge this goal again.

    A pending nudge is already on the bell. A nudge resolved within
    ``GOAL_NUDGE_COOLDOWN_DAYS`` was answered — approved ("keep active") or
    dismissed (the silent "not now") — so the next generation run must not ask
    the same question back.
    """
    resolved_cutoff = to_naive_utc(datetime.now(UTC) - timedelta(days=GOAL_NUDGE_COOLDOWN_DAYS))
    result = await db.execute(
        select(Suggestion.id)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.type == "goal_nudge",
            Suggestion.goal_id == goal_id,
            or_(
                Suggestion.status == "pending",
                and_(
                    Suggestion.status.in_(("approved", "dismissed")),
                    Suggestion.resolved_at >= resolved_cutoff,
                ),
            ),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def generate_goal_nudges(db: AsyncSession, user_id: str) -> list[Suggestion]:
    """Stage unprompted goal nudges for goals that are inactive or slipping.

    This is coach-initiated contact, so the user's global push level gates it
    (#170): below ``Initiation.GOAL_NUDGE`` the coach says nothing and no
    suggestion rows are staged. The composer is told the user's real level.
    """
    nudges: list[Suggestion] = []
    today = await user_today(db, user_id)
    slippage_cutoff = today - timedelta(days=settings.goal_slippage_window_days)

    user_settings = await get_user_settings(db, user_id)
    push_level = user_settings.push_level
    if not allows_initiation(push_level, Initiation.GOAL_NUDGE):
        logger.info("Goal nudges suppressed by push level=%s user=%s", push_level, user_id)
        return nudges

    llm = get_llm_client(settings.simple_model)
    composer = GoalNudgeComposer(llm)

    async def _compose_or_fallback(
        *,
        goal_name: str,
        why: str,
        trigger: str,
        last_progress_date: str | None,
        fallback: str,
    ) -> str:
        try:
            result = await composer.compose(
                goal_name=goal_name,
                why=why,
                trigger=trigger,
                last_progress_date=last_progress_date,
                push_level=push_level,
            )
            return result.body_text
        except Exception:
            logger.warning("Goal nudge composer failed; using fallback")
            return fallback

    completed_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "completed")
    )
    inactive_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "inactive")
    )
    inactive_list = list(inactive_goals.scalars().all())

    if inactive_list:
        completed_list = list(completed_goals.scalars().all())
        for inactive in inactive_list:
            if await _goal_nudge_quiet(db, user_id, inactive.id):
                continue

            if completed_list:
                completed_name = completed_list[0].name
                fallback = f"You finished '{completed_name}' — want to activate '{inactive.name}'?"
                trigger = "activate_after_completion"
            else:
                fallback = f"Want to activate '{inactive.name}'?"
                trigger = "reactivate_inactive"

            body = await _compose_or_fallback(
                goal_name=inactive.name,
                why=inactive.why,
                trigger=trigger,
                last_progress_date=None,
                fallback=fallback,
            )

            nudge = Suggestion(
                user_id=user_id,
                type="goal_nudge",
                body_text=body,
                parsed_data={"action": "activate", "target_goal_id": inactive.id},
                goal_id=inactive.id,
                status="pending",
            )
            db.add(nudge)
            nudges.append(nudge)
            break

    active_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    for goal in active_goals.scalars().all():
        progress = await db.execute(
            select(GoalProgress).where(
                GoalProgress.goal_id == goal.id,
                GoalProgress.date >= slippage_cutoff,
            )
        )
        recent_progress = list(progress.scalars().all())
        if not recent_progress:
            if await _goal_nudge_quiet(db, user_id, goal.id):
                continue

            fallback = f"Haven't seen activity on '{goal.name}' lately. Keep it active or park it?"
            body = await _compose_or_fallback(
                goal_name=goal.name,
                why=goal.why,
                trigger="slippage",
                last_progress_date=None,
                fallback=fallback,
            )

            nudge = Suggestion(
                user_id=user_id,
                type="goal_nudge",
                body_text=body,
                parsed_data={"action": "park_or_keep", "target_goal_id": goal.id},
                goal_id=goal.id,
                status="pending",
            )
            db.add(nudge)
            nudges.append(nudge)

    await db.flush()
    logger.info("Generated %d goal nudges user=%s", len(nudges), user_id)
    return nudges
