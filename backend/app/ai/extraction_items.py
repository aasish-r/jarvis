"""Typed extraction items: the one schema gate for the extraction pipeline.

Extraction output used to be an untyped ``parsed_data`` dict that only the
suggestion materializer validated, item by item, *after* the LLM run — so a
malformed item aborted the entry's whole run and the shape every item had to
satisfy lived in the materializer rather than at the boundary where untrusted
model output enters. This module makes the item shapes explicit and reuses the
**same Pydantic input models the Capabilities use** for the materializer types
(``TaskCreate``, ``NutritionCreate``, ``FitnessCreate``, ``WeightLogCreate``,
``SleepLogCreate``, ``MentalFitnessLogCreate``, ``GenericEventCreate``,
``GoalProgressCreate``, ``LearningCreate``, ``EvidenceCreate``,
``HealthOccurrenceCreate``). See ``docs/adr/0051-one-task-creation-path.md``
(phase-B addendum) and ADR-0040.

Two consumers share these shapes, so they cannot drift:

* the extraction pipeline (:mod:`app.ai.extraction_pipeline`) validates every
  model-produced item here and **drops** a malformed or invented one instead of
  aborting the run — a hallucinated item is worth at most that item;
* the suggestion materializer (``app.domains.suggestions.service``) validates
  the staged row here before it writes, which is the same model set it used to
  restate locally.

A type outside :data:`TYPED_ITEM_MODELS` is either an action/health type with
its own contract (validated by the materializer) or genuinely unknown (dropped
by the pipeline). Validation never mutates ``parsed_data``: the stored dict keeps
the model's string dates/times because the materializers parse them themselves.
"""

from __future__ import annotations

import logging
from datetime import date, time

from pydantic import BaseModel, ValidationError

from app.ai.prompts import (
    BASE_EXTRACTION_ITEM_TYPES,
    EXTRACTION_ITEM_TYPES,
    REFLECTION_EXTRACTION_ITEM_TYPES,
)
from app.domains.events.schemas import GenericEventCreate
from app.domains.fitness.schemas import FitnessCreate, WeightLogCreate
from app.domains.goals.schemas import GoalProgressCreate
from app.domains.health.schemas import HealthOccurrenceCreate
from app.domains.learnings.schemas import EvidenceCreate, LearningCreate
from app.domains.mental.schemas import MentalFitnessLogCreate
from app.domains.nutrition.schemas import MealIngredientItem, NutritionCreate, NutritionSkipCreate
from app.domains.sleep.schemas import SleepLogCreate
from app.domains.tasks.schemas import TaskCreate

logger = logging.getLogger(__name__)


class TomorrowCandidate(BaseModel):
    """The ``tomorrow_candidate`` parsed shape (planner preference, no row)."""

    target_task_id: str | None = None
    prefer_tomorrow: bool = True


#: The type vocabulary the prompt offers and the pipeline enforces. Re-exported
#: here so the prompt and the gate read one source of truth.
ITEM_TYPES = EXTRACTION_ITEM_TYPES
BASE_ITEM_TYPES = BASE_EXTRACTION_ITEM_TYPES
REFLECTION_ITEM_TYPES = REFLECTION_EXTRACTION_ITEM_TYPES

#: Suggestion/extraction type -> the Capability/domain input model its
#: ``parsed_data`` must satisfy. This is the same model set the materializer
#: validates a staged row against; the extraction pipeline validates it at the
#: boundary, before anything is written.
TYPED_ITEM_MODELS: dict[str, type[BaseModel]] = {
    "task": TaskCreate,
    "meal": NutritionCreate,
    "meal_skip": NutritionSkipCreate,
    "workout": FitnessCreate,
    "weight": WeightLogCreate,
    "sleep": SleepLogCreate,
    "mood": MentalFitnessLogCreate,
    "mental": MentalFitnessLogCreate,
    "event": GenericEventCreate,
    "fitness_milestone": GenericEventCreate,
    "goal_progress": GoalProgressCreate,
    "learning": LearningCreate,
    "learning_evidence": EvidenceCreate,
    "physical_health_issue": HealthOccurrenceCreate,
    "mental_health_issue": HealthOccurrenceCreate,
}


def _parse_date(value: str | date | None) -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _parse_time(value: str | time | None) -> time | None:
    if value is None or isinstance(value, time):
        return value
    try:
        hours, minutes = str(value).split(":")[:2]
        return time(int(hours), int(minutes))
    except (ValueError, IndexError):
        return None


def _schema_data(model: type[BaseModel], parsed: dict, **defaults) -> dict:
    """Only the fields the model knows, plus the materializer's defaults."""
    known = {key: value for key, value in parsed.items() if key in model.model_fields}
    return {**known, **defaults}


def _validate_task(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    TaskCreate.model_validate(
        _schema_data(
            TaskCreate,
            parsed,
            title=parsed.get("title") or body_text,
            goal_id=parsed.get("goal_id") or goal_id,
        )
    )


def _validate_meal(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    NutritionCreate.model_validate(
        _schema_data(
            NutritionCreate,
            parsed,
            date=source_date,
            meal_type=parsed.get("meal_type") or "meal",
            description=parsed.get("description") or parsed.get("meal_name") or "meal",
        )
    )
    for ingredient in parsed.get("ingredients") or []:
        MealIngredientItem.model_validate(ingredient)


def _validate_meal_skip(
    parsed: dict, body_text: str, goal_id: str | None, source_date: date
) -> None:
    # The service-level check maps a bad meal_type to a clear 4xx; the shape is
    # the domain's own input model here.
    NutritionSkipCreate.model_validate(
        {"date": _parse_date(parsed.get("date")) or source_date, **parsed}
    )


def _validate_workout(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    FitnessCreate.model_validate(
        _schema_data(
            FitnessCreate,
            parsed,
            date=source_date,
            log_type=parsed.get("log_type") or "workout",
        )
    )


def _validate_weight(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    WeightLogCreate.model_validate(
        _schema_data(
            WeightLogCreate,
            parsed,
            weight_kg=parsed.get("weight_kg"),
            date=_parse_date(parsed.get("date")) or source_date,
        )
    )


def _validate_sleep(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    SleepLogCreate.model_validate(
        _schema_data(SleepLogCreate, parsed, date=_parse_date(parsed.get("date")) or source_date)
    )


def _validate_mental(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    MentalFitnessLogCreate.model_validate(
        _schema_data(
            MentalFitnessLogCreate,
            parsed,
            date=_parse_date(parsed.get("date")) or source_date,
            session_type=parsed.get("session_type") or "mood",
        )
    )


def _validate_event(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    GenericEventCreate.model_validate(
        _schema_data(
            GenericEventCreate,
            parsed,
            date=_parse_date(parsed.get("date")) or source_date,
            event_type=parsed.get("event_type") or "general",
            title=body_text,
        )
    )


def _validate_fitness_milestone(
    parsed: dict, body_text: str, goal_id: str | None, source_date: date
) -> None:
    GenericEventCreate.model_validate(
        {
            "date": _parse_date(parsed.get("date")) or source_date,
            "event_type": "fitness_milestone",
            "category": parsed.get("category"),
            "title": parsed.get("title") or body_text,
            "data": {"notes": parsed.get("notes")},
        }
    )


def _validate_goal_progress(
    parsed: dict, body_text: str, goal_id: str | None, source_date: date
) -> None:
    GoalProgressCreate.model_validate(
        {
            "note": parsed.get("note") or body_text,
            "sentiment": parsed.get("sentiment", 3),
            "date": _parse_date(parsed.get("date")) or source_date,
        }
    )


def _validate_learning(
    parsed: dict, body_text: str, goal_id: str | None, source_date: date
) -> None:
    payload = dict(parsed)
    if isinstance(payload.get("tags"), str):
        payload["tags"] = [payload["tags"]] if payload["tags"].strip() else []
    LearningCreate.model_validate(payload)


def _validate_learning_evidence(
    parsed: dict, body_text: str, goal_id: str | None, source_date: date
) -> None:
    if not parsed.get("learning_id"):
        raise ValueError("learning_id is required for learning evidence")
    EvidenceCreate.model_validate(
        _schema_data(
            EvidenceCreate,
            parsed,
            occurred_on=_parse_date(parsed.get("occurred_on")) or source_date,
        )
    )


def _validate_health(parsed: dict, body_text: str, goal_id: str | None, source_date: date) -> None:
    # The materializer's health validation defaults an unstated start date to the
    # source date and derives the domain from the item type; mirror both here so
    # a valid item is not dropped for a default the write would have supplied.
    values = {
        key: parsed[key]
        for key in (
            "issue_name",
            "domain",
            "category",
            "end_date",
            "time_of_day",
            "duration_text",
            "severity",
            "body_area",
            "impact",
            "accompanying",
            "user_context",
            "things_tried",
            "reported_response",
            "note",
        )
        if parsed.get(key) is not None
    }
    values["start_date"] = _parse_date(parsed.get("start_date")) or source_date
    HealthOccurrenceCreate.model_validate(values)


_VALIDATORS = {
    "task": _validate_task,
    "meal": _validate_meal,
    "meal_skip": _validate_meal_skip,
    "workout": _validate_workout,
    "weight": _validate_weight,
    "sleep": _validate_sleep,
    "mood": _validate_mental,
    "mental": _validate_mental,
    "event": _validate_event,
    "fitness_milestone": _validate_fitness_milestone,
    "goal_progress": _validate_goal_progress,
    "learning": _validate_learning,
    "learning_evidence": _validate_learning_evidence,
    "physical_health_issue": _validate_health,
    "mental_health_issue": _validate_health,
}


def validate_item(
    item_type: str,
    parsed_data: dict | None,
    body_text: str,
    *,
    goal_id: str | None = None,
    source_date: date,
) -> None:
    """Validate one item's ``parsed_data`` against its typed input model.

    Raises ``ValueError`` (Pydantic's ``ValidationError`` is a ``ValueError``)
    when the item is malformed. Unknown types and the action types the
    materializer owns are a no-op here.
    """
    validator = _VALIDATORS.get(item_type)
    if validator is not None:
        validator(parsed_data or {}, body_text, goal_id, source_date)


def coerce_extracted_items(
    items: list,
    *,
    source_date: date,
) -> list:
    """Keep only items whose type the prompt offered and whose data is valid.

    This is the untrusted-output boundary: an invented type or a malformed
    payload is logged and dropped, never raised, so one bad item can no longer
    abort an extraction run (prod 2026-10-26 echoed a triage flag back as a
    type and the materializer's registry raised for the whole entry).
    """
    kept: list = []
    unknown: set[str] = set()
    malformed: list[tuple[str, str]] = []
    for item in items:
        if item.type not in ITEM_TYPES:
            unknown.add(item.type)
            continue
        try:
            validate_item(
                item.type,
                item.parsed_data,
                item.body_text,
                goal_id=item.goal_id,
                source_date=source_date,
            )
        except ValidationError as exc:
            malformed.append((item.type, str(exc).splitlines()[0]))
            continue
        except ValueError as exc:
            malformed.append((item.type, str(exc).splitlines()[0]))
            continue
        kept.append(item)
    if unknown:
        logger.warning(
            "Dropping %d extracted item(s) with unknown type(s): %s",
            sum(1 for item in items if item.type in unknown),
            sorted(unknown),
        )
    if malformed:
        logger.warning(
            "Dropping %d extracted item(s) that failed typed validation: %s",
            len(malformed),
            malformed,
        )
    return kept
