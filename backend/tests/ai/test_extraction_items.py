"""The typed extraction-item boundary (``app.ai.extraction_items``).

Extraction output enters the system as untrusted model text. This module is the
one gate: an item whose type the prompt never offered, or whose ``parsed_data``
cannot satisfy the Pydantic input model its materializer uses, is dropped and
logged — never raised. That is what keeps one hallucinated item from aborting an
entry's whole run (prod 2026-10-26: a triage flag echoed back as a type 500'd a
manual rebuild).

The models are the same ones the Capabilities use for the materializer types, so
the extraction boundary and the approval boundary cannot drift (ADR-0051 phase-B
addendum, ADR-0047's "one shape authority" principle applied to extraction).
"""

from __future__ import annotations

import logging
from datetime import date

import pytest

from app.ai.extraction_items import (
    ITEM_TYPES,
    TYPED_ITEM_MODELS,
    coerce_extracted_items,
    validate_item,
)
from app.ai.schemas import ExtractedItem
from app.domains.events.schemas import GenericEventCreate
from app.domains.fitness.schemas import FitnessCreate, WeightLogCreate
from app.domains.goals.schemas import GoalProgressCreate
from app.domains.health.schemas import HealthOccurrenceCreate
from app.domains.learnings.schemas import EvidenceCreate, LearningCreate
from app.domains.mental.schemas import MentalFitnessLogCreate
from app.domains.nutrition.schemas import NutritionCreate, NutritionSkipCreate
from app.domains.sleep.schemas import SleepLogCreate
from app.domains.tasks.schemas import TaskCreate

TODAY = date(2026, 10, 28)


def _item(
    type: str = "task",
    *,
    body_text: str = "Call amma",
    parsed_data: dict | None = None,
    confidence: float = 0.9,
) -> ExtractedItem:
    return ExtractedItem(
        type=type,
        body_text=body_text,
        parsed_data=parsed_data if parsed_data is not None else {"title": body_text},
        confidence=confidence,
    )


def test_typed_models_are_the_capability_input_models():
    """T8 receipt coverage: every create type maps to the domain model it writes."""
    assert {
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
    } == TYPED_ITEM_MODELS


def test_every_receipt_entity_kind_has_a_typed_writer():
    """The receipt's entity vocabulary (T8) is what the gate must type."""
    from app.domains.journal.receipts import (
        EVENT,
        GOAL_PROGRESS,
        HEALTH,
        LEARNING,
        LEARNING_EVIDENCE,
        MEAL,
        MENTAL,
        SLEEP,
        TASK,
        WEIGHT,
        WORKOUT,
    )

    item_kind = {
        TASK: {"task"},
        WORKOUT: {"workout"},
        MEAL: {"meal", "meal_skip"},
        WEIGHT: {"weight"},
        SLEEP: {"sleep"},
        MENTAL: {"mood", "mental"},
        EVENT: {"event", "fitness_milestone"},
        GOAL_PROGRESS: {"goal_progress"},
        LEARNING: {"learning"},
        LEARNING_EVIDENCE: {"learning_evidence"},
        HEALTH: {"physical_health_issue", "mental_health_issue"},
    }
    assert len(item_kind) == 11
    for types in item_kind.values():
        assert types <= ITEM_TYPES
        for item_type in types:
            assert item_type in TYPED_ITEM_MODELS


def test_task_item_validated_against_task_create():
    validate_item("task", {"title": "Call amma", "priority": 3}, "Call amma", source_date=TODAY)


def test_task_item_defaults_title_from_body_text():
    validate_item("task", {"priority": 3}, "Call amma", source_date=TODAY)


def test_task_item_with_invalid_priority_is_rejected():
    with pytest.raises(ValueError):
        validate_item("task", {"title": "Call amma", "priority": 9}, "Call amma", source_date=TODAY)


def test_weight_item_requires_weight_kg():
    validate_item("weight", {"weight_kg": 72.4}, "72.4kg", source_date=TODAY)
    with pytest.raises(ValueError):
        validate_item("weight", {"notes": "no number"}, "weighed in", source_date=TODAY)


def test_meal_item_validates_ingredients():
    parsed = {
        "meal_type": "lunch",
        "description": "paneer",
        "ingredients": [{"name": "paneer", "qty": 200, "unit": "g"}],
    }
    validate_item("meal", parsed, "200g paneer", source_date=TODAY)
    bad = {**parsed, "ingredients": [{"name": "paneer"}]}
    with pytest.raises(ValueError):
        validate_item("meal", bad, "200g paneer", source_date=TODAY)


def test_learning_tags_string_is_normalised_before_validation():
    validate_item(
        "learning",
        {"title": "Start small", "lesson": "A 30-min start is useful.", "tags": "momentum"},
        "lesson",
        source_date=TODAY,
    )


def test_an_invented_type_is_dropped(caplog):
    items = [_item("journal_reflection", body_text="A good day", parsed_data={}), _item()]
    with caplog.at_level(logging.WARNING, logger="app.ai.extraction_items"):
        kept = coerce_extracted_items(items, source_date=TODAY)
    assert [item.type for item in kept] == ["task"]
    assert "unknown type" in caplog.text.lower()


def test_a_malformed_item_is_dropped_and_never_raises(caplog):
    items = [
        _item("weight", body_text="Weighed myself", parsed_data={}),
        _item(),
    ]
    with caplog.at_level(logging.WARNING, logger="app.ai.extraction_items"):
        kept = coerce_extracted_items(items, source_date=TODAY)
    assert [item.type for item in kept] == ["task"]
    assert "typed validation" in caplog.text.lower()


def test_action_types_pass_through_for_their_own_contract():
    """task_action/task_update/tomorrow_candidate are validated by the materializer."""
    for item_type in ("task_action", "task_update", "tomorrow_candidate"):
        validate_item(item_type, {"target_task_id": "t1"}, "do it", source_date=TODAY)


def test_coerce_keeps_unknown_types_out_of_the_materializer():
    """The type vocabulary is one source of truth shared with the prompt."""
    from app.ai.prompts import EXTRACTION_ITEM_TYPES

    assert ITEM_TYPES == EXTRACTION_ITEM_TYPES
