"""The rail-native review write Capabilities (#rail-native suggestion review).

`suggestions.update` / `approve` / `dismiss` are the chat half of the review: the
Pane edits the same staged row over REST. These tests pin the shared field-edit
seam, the focus resolution from the rendered `suggestions.review` reference, the
refreshed View Reference every write returns, and the one hidden, lenient undo.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.suggestions import suggestion_review_view
from app.core.auth.service import create_token
from app.core.time import today as user_today
from app.domains.assistant_actions import service as actions_service
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.suggestions import service as suggestions_service
from app.domains.suggestions.coaching import COACHING_CHECK_BACK
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.service import list_tasks

WRITE_CAPABILITIES = (
    "suggestions.update",
    "suggestions.approve",
    "suggestions.dismiss",
)


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _run(db, user, name: str, payload: dict):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    params = capability.input_schema.model_validate(payload)
    return await capability.run(_context(db, user), params)


def _suggestion(user_id: str, *, parsed: dict | None = None, type_: str = "task", **fields):
    return Suggestion(
        user_id=user_id,
        type=type_,
        body_text=fields.pop("body_text", "Spend 1 hour on up-skilling"),
        parsed_data=parsed if parsed is not None else {"title": "Up-skill"},
        status=fields.pop("status", "pending"),
        **fields,
    )


async def _open_review(db, user, suggestion) -> None:
    """Put the suggestion's review Pane in the active Conversation's history."""
    conversation = await get_or_create_active(db, user.id)
    await append_message(
        db,
        conversation.id,
        "assistant",
        "Let's review this suggestion.",
        view_references=[suggestion_review_view(suggestion).to_dict()],
    )


async def _other_user(db):
    from app.core.models import User

    other = User(email="other-review@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    return other


# --- registration -----------------------------------------------------------


def test_the_review_writes_are_registered_writes_and_restore_is_hidden():
    registry = build_default_registry()

    for name in WRITE_CAPABILITIES:
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.write, name
        assert capability.hidden is False, name
        assert capability.core is False, name

    restore = registry.get("suggestions.restore")
    assert restore is not None
    assert restore.permission_scope is PermissionScope.write
    assert restore.hidden is True
    assert restore.core is False


# --- suggestions.update -----------------------------------------------------


async def test_update_edits_the_staged_fields_and_returns_the_review_view(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    result = await _run(
        db,
        sample_user,
        "suggestions.update",
        {
            "suggestion_id": suggestion.id,
            "title": "Up-skill for 1 hour",
            "priority": 2,
            "estimated_minutes": 60,
            "repeat": {"freq": "daily"},
            "due_date": "2026-11-02",
            "scheduled_time": "07:30",
        },
    )

    await db.refresh(suggestion)
    parsed = suggestion.parsed_data
    assert parsed["title"] == "Up-skill for 1 hour"
    assert parsed["priority"] == 2
    assert parsed["estimated_minutes"] == 60
    assert parsed["due_date"] == "2026-11-02"
    assert parsed["scheduled_time"] == "07:30"
    assert parsed["repeat"]["freq"] == "daily"
    assert parsed["repeat"]["interval"] == 1  # canonical defaults, not a partial guess
    assert isinstance(parsed["repeat"], dict)  # JSON-native, never a model instance
    assert parsed["repeat_label"] == "Daily"  # server owns the wording
    assert result.output["suggestion_id"] == suggestion.id
    assert result.output["type"] == "task"
    assert result.output["title"] == "Up-skill for 1 hour"
    assert [view.component_id for view in result.views] == ["suggestions.review"]
    snapshot = result.views[0].params["suggestion"]
    assert snapshot["id"] == suggestion.id
    assert snapshot["parsed_data"]["title"] == "Up-skill for 1 hour"
    assert isinstance(snapshot["created_at"], str)
    assert result.undo is not None
    assert result.undo.capability == "suggestions.restore"


async def test_update_null_clears_a_field(db, sample_user):
    suggestion = _suggestion(
        sample_user.id, parsed={"title": "Up-skill", "repeat": {"freq": "daily"}}
    )
    db.add(suggestion)
    await db.flush()

    await _run(
        db, sample_user, "suggestions.update", {"suggestion_id": suggestion.id, "repeat": None}
    )

    await db.refresh(suggestion)
    assert "repeat" not in suggestion.parsed_data
    assert "repeat_label" not in suggestion.parsed_data


async def test_update_resolves_the_suggestion_open_in_the_conversation(db, sample_user):
    open_one = _suggestion(sample_user.id, parsed={"title": "Open one"})
    other = _suggestion(sample_user.id, parsed={"title": "Another"})
    db.add_all([open_one, other])
    await db.flush()
    await _open_review(db, sample_user, open_one)

    result = await _run(db, sample_user, "suggestions.update", {"priority": 1})

    await db.refresh(open_one)
    await db.refresh(other)
    assert open_one.parsed_data["priority"] == 1
    assert "priority" not in other.parsed_data
    assert result.output["suggestion_id"] == open_one.id


async def test_update_without_an_open_suggestion_asks_the_user_to_open_one(db, sample_user):
    with pytest.raises(ValueError, match="No suggestion is open"):
        await _run(db, sample_user, "suggestions.update", {"priority": 2})


async def test_update_rejects_non_task_and_resolved_suggestions(db, sample_user):
    workout = _suggestion(sample_user.id, type_="workout", parsed={"log_type": "workout"})
    resolved = _suggestion(sample_user.id, status="dismissed")
    db.add_all([workout, resolved])
    await db.flush()

    with pytest.raises(ValueError, match="Only task suggestions"):
        await _run(
            db, sample_user, "suggestions.update", {"suggestion_id": workout.id, "title": "x"}
        )
    with pytest.raises(ValueError, match="already dismissed"):
        await _run(
            db, sample_user, "suggestions.update", {"suggestion_id": resolved.id, "title": "x"}
        )


async def test_update_rejects_an_invalid_repeat_without_writing(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    with pytest.raises(ValueError, match="weekday mask"):
        await _run(
            db,
            sample_user,
            "suggestions.update",
            {"suggestion_id": suggestion.id, "repeat": {"freq": "daily", "weekdays": [0]}},
        )

    await db.refresh(suggestion)
    assert suggestion.parsed_data == {"title": "Up-skill"}


async def test_update_needs_at_least_one_field(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    with pytest.raises(ValueError, match="No fields to update"):
        await _run(db, sample_user, "suggestions.update", {"suggestion_id": suggestion.id})


async def test_update_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    theirs = _suggestion(other.id)
    db.add(theirs)
    await db.flush()

    with pytest.raises(ValueError, match="No suggestion with id"):
        await _run(
            db, sample_user, "suggestions.update", {"suggestion_id": theirs.id, "title": "x"}
        )


# --- undo: one hidden, lenient restore --------------------------------------


async def test_update_undo_restores_the_previous_snapshot(db, sample_user):
    suggestion = _suggestion(sample_user.id, parsed={"title": "Up-skill", "priority": 3})
    db.add(suggestion)
    await db.flush()

    result = await _run(
        db,
        sample_user,
        "suggestions.update",
        {"suggestion_id": suggestion.id, "title": "Renamed", "priority": 1},
    )
    undo = result.undo
    assert undo is not None
    assert undo.capability == "suggestions.restore"

    restored = await _run(db, sample_user, "suggestions.restore", undo.params)

    await db.refresh(suggestion)
    assert suggestion.parsed_data == {"title": "Up-skill", "priority": 3}
    assert restored.output["restored"] is True

    # Restoring again is a quiet no-op, never an error.
    again = await _run(db, sample_user, "suggestions.restore", undo.params)
    assert again.output["restored"] is False

    # And a missing row is just as quiet.
    missing = await _run(
        db, sample_user, "suggestions.restore", {"suggestion_id": "gone", "reopen": True}
    )
    assert missing.output == {"suggestion_id": "gone", "status": "missing", "restored": False}


async def test_restore_is_lenient_after_the_suggestion_was_resolved(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    result = await _run(
        db, sample_user, "suggestions.update", {"suggestion_id": suggestion.id, "title": "Renamed"}
    )
    assert result.undo is not None

    created = await suggestions_service.approve_suggestion(db, suggestion)
    assert created["table"] == "tasks"

    restored = await _run(db, sample_user, "suggestions.restore", result.undo.params)

    await db.refresh(suggestion)
    assert suggestion.status == "approved"
    assert restored.output["restored"] is False
    assert [task_title for task_title in await _task_titles(db, sample_user)] == ["Renamed"]


async def _task_titles(db, user) -> list[str]:
    return [task.title for task in await list_tasks(db, user.id)]


# --- suggestions.approve ----------------------------------------------------


async def test_approve_materializes_the_suggestion_and_refreshes_the_view(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    result = await _run(db, sample_user, "suggestions.approve", {"suggestion_id": suggestion.id})

    await db.refresh(suggestion)
    assert suggestion.status == "approved"
    assert result.output["table"] == "tasks"
    assert result.output["created_id"] is not None
    assert result.undo is None
    assert [view.component_id for view in result.views] == ["suggestions.review"]
    assert [task.title for task in await list_tasks(db, sample_user.id)] == ["Up-skill"]


async def test_approve_rejects_a_check_back(db, sample_user):
    check_back = _suggestion(
        sample_user.id,
        type_=COACHING_CHECK_BACK,
        parsed={"task_id": "t1", "due_at": "2026-10-20", "expires_at": "2026-10-30"},
    )
    db.add(check_back)
    await db.flush()

    with pytest.raises(ValueError, match="opened, not approved"):
        await _run(db, sample_user, "suggestions.approve", {"suggestion_id": check_back.id})


# --- suggestions.dismiss + its undo ----------------------------------------


async def test_dismiss_offers_a_reopen_undo(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    result = await _run(db, sample_user, "suggestions.dismiss", {"suggestion_id": suggestion.id})

    await db.refresh(suggestion)
    assert suggestion.status == "dismissed"
    assert suggestion.resolved_at is not None
    assert result.undo is not None
    assert result.undo.capability == "suggestions.restore"
    assert result.undo.params == {"suggestion_id": suggestion.id, "reopen": True}
    assert [view.component_id for view in result.views] == ["suggestions.review"]

    restored = await _run(db, sample_user, "suggestions.restore", result.undo.params)

    await db.refresh(suggestion)
    assert suggestion.status == "pending"
    assert suggestion.resolved_at is None
    assert restored.output["restored"] is True


async def test_dismiss_rejects_an_already_resolved_suggestion(db, sample_user):
    suggestion = _suggestion(sample_user.id, status="dismissed")
    db.add(suggestion)
    await db.flush()

    with pytest.raises(ValueError, match="already dismissed"):
        await _run(db, sample_user, "suggestions.dismiss", {"suggestion_id": suggestion.id})


# --- focus resolution details ----------------------------------------------


async def test_resolved_open_pane_and_missing_reference_are_not_focused(db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    await _open_review(db, sample_user, suggestion)

    suggestion.status = "approved"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()

    with pytest.raises(ValueError, match="No suggestion is open"):
        await _run(db, sample_user, "suggestions.update", {"priority": 2})


async def test_update_uses_the_most_recent_pane(db, sample_user):
    first = _suggestion(sample_user.id, parsed={"title": "First"})
    second = _suggestion(sample_user.id, parsed={"title": "Second"})
    db.add_all([first, second])
    await db.flush()
    await _open_review(db, sample_user, first)
    await _open_review(db, sample_user, second)

    result = await _run(db, sample_user, "suggestions.update", {"priority": 1})

    assert result.output["suggestion_id"] == second.id


# --- "the open Pane" is the active Panel Set, not the newest reference --------


async def test_a_later_view_bearing_turn_closes_the_review_for_focus(db, sample_user):
    """The Panel Set rule: "show my tasks" closes the review Pane for the chat too."""
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    await _open_review(db, sample_user, suggestion)
    conversation = await get_or_create_active(db, sample_user.id)
    await append_message(
        db,
        conversation.id,
        "assistant",
        "Here are your tasks.",
        view_references=[
            {"component_id": "tasks.list", "title": "Task list", "params": {"tasks": []}}
        ],
    )
    await db.flush()

    with pytest.raises(ValueError, match="No suggestion is open"):
        await _run(db, sample_user, "suggestions.update", {"priority": 2})


# --- approve echo for no-row recurring creates ------------------------------


async def test_approve_reports_a_future_start_series_in_its_echo(db, sample_user):
    on = await user_today(db, sample_user.id)
    month_day = on.day % 28 + 1  # always a later date (next month on the 28th-31st)
    suggestion = _suggestion(
        sample_user.id,
        parsed={"title": "Pay rent", "repeat": {"freq": "monthly", "month_day": month_day}},
    )
    db.add(suggestion)
    await db.flush()

    result = await _run(db, sample_user, "suggestions.approve", {"suggestion_id": suggestion.id})

    await db.refresh(suggestion)
    assert suggestion.status == "approved"
    assert result.output["table"] == "tasks"
    assert result.output["created_id"] is None
    assert result.output["series_id"]
    assert result.output["repeat_label"].startswith("Monthly on the ")
    assert result.output["first_occurrence_date"]
    assert "schedule starting" in result.output["text"]
    assert "no task row" in result.output["text"]
    assert await list_tasks(db, sample_user.id) == []


async def test_approve_reports_a_quota_in_its_echo(db, sample_user):
    suggestion = _suggestion(
        sample_user.id,
        parsed={
            "title": "Run",
            "repeat": {"cadence": "quota", "period": "week", "target_count": 3},
        },
    )
    db.add(suggestion)
    await db.flush()

    result = await _run(db, sample_user, "suggestions.approve", {"suggestion_id": suggestion.id})

    assert result.output["created_id"] is None
    assert result.output["series_id"]
    assert result.output["repeat_label"] == "3 times a week"
    assert result.output["target_count"] == 3
    assert result.output["period_start"] and result.output["period_end"]
    assert "quota" in result.output["text"]
    assert await list_tasks(db, sample_user.id) == []


async def test_a_chat_written_repeat_is_approved_into_a_recurring_task(db, sample_user):
    """The whole chat path: change the rule, then approve, and the series exists."""
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    await _run(
        db,
        sample_user,
        "suggestions.update",
        {"suggestion_id": suggestion.id, "repeat": {"freq": "daily"}},
    )
    result = await _run(db, sample_user, "suggestions.approve", {"suggestion_id": suggestion.id})

    tasks = await list_tasks(db, sample_user.id)
    assert len(tasks) == 1
    assert tasks[0].series_id is not None
    assert result.output["created_id"] == tasks[0].id


# --- an undo that writes nothing says so ------------------------------------


async def test_undo_after_approval_is_an_honest_no_op(client, db, sample_user):
    suggestion = _suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    update = await _run(
        db, sample_user, "suggestions.update", {"suggestion_id": suggestion.id, "title": "Renamed"}
    )
    assert update.undo is not None

    conversation = await get_or_create_active(db, sample_user.id)
    marker = await append_message(db, conversation.id, "assistant", "Updated the suggestion")
    action = await actions_service.record_action(
        db,
        user_id=sample_user.id,
        conversation_id=conversation.id,
        capability_name="suggestions.update",
        params={"suggestion_id": suggestion.id, "title": "Renamed"},
        undo_capability_name=update.undo.capability,
        undo_params=update.undo.params,
    )
    action.message_id = marker.id
    await db.flush()

    # The user improves it in chat, then approves before pressing undo.
    await suggestions_service.approve_suggestion(db, suggestion)

    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}
    response = await client.post(f"/api/conversation/actions/{action.id}/undo", headers=headers)

    assert response.status_code == 200, response.text
    await db.refresh(action)
    await db.refresh(suggestion)
    assert action.status == "undone"
    assert suggestion.status == "approved"
    thread = (await client.get("/api/conversation", headers=headers)).json()["messages"]
    assert thread[-1]["content"].startswith("Couldn't undo")
    assert "Undone" not in thread[-1]["content"]
