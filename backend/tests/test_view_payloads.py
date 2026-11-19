"""The View Component payload gate (`ViewComponentSpec.params_schema`).

A View Reference's params are the wire contract with the web Pane: the payload
interfaces under ``frontend/src/viewComponents/`` and ``frontend/src/types/`` are
the other half. These tests pin the backend's required-field declaration and the
``render()`` gate that enforces it, so a renamed or dropped required field fails
at the emission seam (or on a model-supplied ``view.show``) instead of rendering
a Pane the web cannot read.

The contract is deliberately loose: only required fields are declared and extra
keys pass through, so payloads may grow without a backend change. A spec that
declares no schema keeps the historical pass-through.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.views import (
    VIEW_COMPONENTS,
    ShowViewInput,
    get_view_component_spec,
    render,
)

BOARD_COLUMNS = (
    "pending_review",
    "confirmed",
    "scheduled",
    "in_progress",
    "done",
    "skipped",
)

VALID_PAYLOADS = {
    "tasks.list": {"tasks": [{"id": "t1", "title": "A task"}]},
    "tasks.board": {"board": {column: [] for column in BOARD_COLUMNS}},
    "tasks.backlog": {"tasks": []},
    "tasks.today": {"date": "2026-10-27", "tasks": [{"id": "t1", "title": "A task"}]},
    "tasks.whiteboard": {},
    "finance.overview": {
        "available_minor": 12956100,
        "currency": "INR",
        "window": {"start": "2026-10-30", "end": "2026-11-29"},
        "components": {
            "money_on_hand_minor": 18450000,
            "card_dues_minor": 1840000,
            "bills_due_minor": 2453900,
            "planned_task_costs_minor": 200000,
            "buffer_minor": 1000000,
        },
    },
    "finance.trends": {
        "total": [{"month": "2026-10", "total_minor": 4822600, "one_off_minor": 529900}],
        "by_head": [{"head_id": None, "name": "Not sorted yet", "total_minor": 308900}],
        "current_month_total_minor": 4822600,
        "current_month_one_off_minor": 529900,
    },
    "finance.review": {
        "transaction": {
            "id": "t1",
            "amount_minor": 388300,
            "occurred_on": "2026-11-12",
            "status": "needs_review",
        },
        "options": [{"label": "Fuel", "patch": {"head": "Fuel"}}],
        "answered": False,
    },
    "finance.renewal": {
        "bill": {"id": "b1", "name": "Netflix", "amount_minor": 64900},
        "cycle": "2026-12-01",
        "options": [{"answer": "keep", "label": "Keep"}],
        "answered": False,
    },
    "suggestions.review": {
        "suggestion": {
            "id": "s1",
            "type": "task",
            "body_text": "Spend 1 hour on up-skilling",
            "parsed_data": {"title": "Up-skill", "repeat": {"freq": "daily"}},
            "goal_id": None,
            "goal_name": None,
            "input_source_id": None,
            "confidence": None,
            "created_at": "2026-10-27T09:00:00",
        }
    },
}


def _context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id, today=date(2026, 10, 27))


def test_every_schema_declaring_component_has_a_valid_payload():
    """Both directions: no schema-declaring spec ships untested, no stale entry.

    The forward parametrized tests walk ``VALID_PAYLOADS``; this one walks
    ``VIEW_COMPONENTS`` so a new component that declares ``params_schema`` fails
    here until it is covered, and a removed component's payload entry cannot
    linger as dead test data.
    """
    declaring = {spec.id for spec in VIEW_COMPONENTS if spec.params_schema is not None}

    assert declaring == set(VALID_PAYLOADS), (
        f"schema-declaring components with no valid payload: {sorted(declaring - set(VALID_PAYLOADS))}; "
        f"stale VALID_PAYLOADS entries: {sorted(set(VALID_PAYLOADS) - declaring)}"
    )


@pytest.mark.parametrize("component_id", sorted(VALID_PAYLOADS))
def test_each_declared_schema_accepts_a_valid_payload(component_id):
    spec = get_view_component_spec(component_id)
    assert spec is not None
    assert spec.params_schema is not None, f"{component_id} must declare its payload schema"

    view = render(component_id, params=VALID_PAYLOADS[component_id])

    assert view.component_id == component_id
    assert view.params == VALID_PAYLOADS[component_id]


@pytest.mark.parametrize("component_id", sorted(VALID_PAYLOADS))
def test_a_declared_schema_allows_extra_keys(component_id):
    """Extras at every level pass through: the contract is required fields only."""
    params = {
        **VALID_PAYLOADS[component_id],
        "payload_version": 2,
        "future_field": {"nested": [1, 2]},
    }

    view = render(component_id, params=params)

    assert view.params == params


def test_task_items_may_carry_extra_fields():
    task = {"id": "t1", "title": "A task", "status": "confirmed", "future_field": 1}

    view = render("tasks.list", params={"tasks": [task], "next_cursor": "c2"})

    assert view.params == {"tasks": [task], "next_cursor": "c2"}


# (component id, invalid payload, the field the error must name).
INVALID_PAYLOADS = (
    ("tasks.list", {"items": [{"id": "t1", "title": "A task"}]}, "tasks"),
    ("tasks.list", {"tasks": [{"title": "No id"}]}, "tasks.0.id"),
    ("tasks.board", {"columns": {}}, "board"),
    ("tasks.backlog", {"tasks": [{"id": "t1"}]}, "tasks.0.title"),
    ("tasks.today", {"date": "2026-10-27"}, "tasks"),
)


@pytest.mark.parametrize(("component_id", "params", "field"), INVALID_PAYLOADS)
def test_a_missing_or_renamed_field_raises_with_the_component_id(component_id, params, field):
    with pytest.raises(ValueError) as excinfo:
        render(component_id, params=params)

    message = str(excinfo.value)
    assert component_id in message
    assert field in message
    assert "validation error" in message.lower()


def test_an_omitted_payload_raises_when_required_fields_are_missing():
    with pytest.raises(ValueError, match="tasks.board"):
        render("tasks.board")


def test_a_spec_without_a_schema_still_forwards_params_untouched():
    schema_less = [spec for spec in VIEW_COMPONENTS if spec.params_schema is None]
    assert schema_less, "the pass-through path must stay covered by a real spec"
    spec = schema_less[0]
    params = {"anything": {"nested": [1, 2]}, "date": "2026-10-27"}

    view = render(spec.id, params=params)

    assert view.params == params
    assert render(spec.id).params == {}


@pytest.mark.parametrize("component_id", sorted(VALID_PAYLOADS))
async def test_view_show_accepts_every_valid_payload(db, sample_user, component_id):
    capability = build_default_registry().get("view.show")
    assert capability is not None

    result = await capability.run(
        _context(db, sample_user),
        ShowViewInput(component_id=component_id, params=VALID_PAYLOADS[component_id]),
    )

    assert result.views[0].component_id == component_id
    assert result.views[0].params == VALID_PAYLOADS[component_id]


async def test_view_show_rejects_invalid_model_params(db, sample_user):
    capability = build_default_registry().get("view.show")
    assert capability is not None

    with pytest.raises(ValueError) as excinfo:
        await capability.run(
            _context(db, sample_user),
            ShowViewInput(component_id="tasks.list", params={"items": []}),
        )

    message = str(excinfo.value)
    assert "tasks.list" in message
    assert "tasks" in message
    assert "validation error" in message.lower()
