"""Opening a bell suggestion in the Conversation (rail-native review).

The bell pulls; opening a suggestion seeds one assistant turn carrying the
`suggestions.review` Pane, so the review happens in the rail instead of a modal.
These tests pin the seed route's message/view contract, its idempotency (a
re-tap never stacks prompts, and returns a *fresh* snapshot), and its 404/409
guards for the types that open their own way (check-backs, expired coaching).
"""

from __future__ import annotations

from app.core.auth.service import create_token
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.goals.models import Goal
from app.domains.learnings.models import Learning
from app.domains.suggestions.models import Suggestion

OPEN_COMPONENT_ID = "suggestions.review"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _pair_device(client, user_id: str) -> str:
    headers = _headers(user_id)
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    return exchange.json()["token"]


def _task_suggestion(user_id: str, *, body: str = "Spend 1 hour on up-skilling", **fields):
    return Suggestion(
        user_id=user_id,
        type=fields.pop("type_", "task"),
        body_text=body,
        parsed_data=fields.pop("parsed", {"title": "Up-skill"}),
        status=fields.pop("status", "pending"),
        **fields,
    )


async def _open(client, user_id: str, suggestion_id: str, *, headers=None):
    return await client.post(
        f"/api/conversation/suggestions/{suggestion_id}/open",
        headers=headers or _headers(user_id),
    )


async def _messages(client, user_id: str) -> list[dict]:
    thread = await client.get("/api/conversation", headers=_headers(user_id))
    return thread.json()["messages"]


# --- the seed turn ----------------------------------------------------------


async def test_open_seeds_the_review_turn_with_the_view_reference(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    response = await _open(client, sample_user.id, suggestion.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "executed"
    assert body["message_id"]
    assert [view["component_id"] for view in body["views"]] == [OPEN_COMPONENT_ID]
    snapshot = body["views"][0]["params"]["suggestion"]
    assert snapshot["id"] == suggestion.id
    assert snapshot["type"] == "task"
    assert snapshot["body_text"] == "Spend 1 hour on up-skilling"
    assert snapshot["parsed_data"] == {"title": "Up-skill"}
    # Persisted into messages.view_references JSON: strings only.
    assert isinstance(snapshot["created_at"], str)
    assert snapshot["goal_id"] is None
    assert snapshot["goal_name"] is None

    messages = await _messages(client, sample_user.id)
    assert len(messages) == 1
    seeded = messages[0]
    assert seeded["role"] == "assistant"
    assert seeded["id"] == body["message_id"]
    assert "Spend 1 hour" in seeded["content"] or "Up-skill" in seeded["content"]
    assert seeded["view_references"][0]["component_id"] == OPEN_COMPONENT_ID
    assert seeded["view_references"][0]["params"]["suggestion"]["id"] == suggestion.id


async def test_the_seed_copy_names_the_change_examples(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    response = await _open(client, sample_user.id, suggestion.id)

    content = (await _messages(client, sample_user.id))[0]["content"]
    assert response.status_code == 200
    assert "Let's review this suggestion" in content
    assert "make it repeat daily" in content
    assert "edit it on the right" in content
    assert "Approve it when it looks right" in content


async def test_the_seed_copy_truncates_a_long_title(client, db, sample_user):
    suggestion = _task_suggestion(
        sample_user.id,
        parsed={"title": "A very long suggestion title " * 12},
    )
    db.add(suggestion)
    await db.flush()

    await _open(client, sample_user.id, suggestion.id)

    content = (await _messages(client, sample_user.id))[0]["content"]
    assert "…" in content


async def test_open_carries_the_goal_name_and_created_at(client, db, sample_user):
    goal = Goal(user_id=sample_user.id, name="Learn Spanish", category="personal", status="active")
    db.add(goal)
    await db.flush()
    suggestion = _task_suggestion(sample_user.id, goal_id=goal.id)
    db.add(suggestion)
    await db.flush()

    response = await _open(client, sample_user.id, suggestion.id)

    snapshot = response.json()["views"][0]["params"]["suggestion"]
    assert snapshot["goal_name"] == "Learn Spanish"
    assert snapshot["goal_id"] == goal.id
    assert snapshot["confidence"] is None
    assert snapshot["input_source_id"] is None
    assert snapshot["created_at"]


async def test_open_carries_the_learning_title_for_evidence_review(client, db, sample_user):
    learning = Learning(
        user_id=sample_user.id,
        title="Morning focus",
        lesson="Start with the hard thing.",
    )
    db.add(learning)
    await db.flush()
    suggestion = _task_suggestion(
        sample_user.id,
        type_="learning_evidence",
        body="Followed the lesson",
        parsed={
            "learning_id": learning.id,
            "polarity": "followed",
            "summary": "Did the hard thing first.",
        },
    )
    db.add(suggestion)
    await db.flush()

    response = await _open(client, sample_user.id, suggestion.id)

    snapshot = response.json()["views"][0]["params"]["suggestion"]
    assert snapshot["learning_title"] == "Morning focus"


# --- idempotency ------------------------------------------------------------


async def test_reopening_the_same_suggestion_does_not_stack_messages(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    first = await _open(client, sample_user.id, suggestion.id)
    second = await _open(client, sample_user.id, suggestion.id)

    assert first.json()["message_id"] == second.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 1


async def test_reopening_returns_a_fresh_snapshot_after_an_edit(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    first = await _open(client, sample_user.id, suggestion.id)

    suggestion.parsed_data = {"title": "Up-skill for 1 hour", "repeat": {"freq": "daily"}}
    await db.flush()

    second = await _open(client, sample_user.id, suggestion.id)

    assert second.json()["message_id"] == first.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 1
    snapshot = second.json()["views"][0]["params"]["suggestion"]
    assert snapshot["parsed_data"]["title"] == "Up-skill for 1 hour"
    assert snapshot["parsed_data"]["repeat"] == {"freq": "daily"}


async def test_reopening_after_chat_does_not_stack_a_second_seed(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    first = await _open(client, sample_user.id, suggestion.id)

    conversation = await get_or_create_active(db, sample_user.id)
    await append_message(db, conversation.id, "user", "make it repeat daily")
    await db.flush()

    second = await _open(client, sample_user.id, suggestion.id)

    assert second.json()["message_id"] == first.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 2


async def test_opening_another_suggestion_appends_its_own_turn(client, db, sample_user):
    first = _task_suggestion(sample_user.id, parsed={"title": "First"})
    second = _task_suggestion(sample_user.id, parsed={"title": "Second"})
    db.add_all([first, second])
    await db.flush()

    first_open = await _open(client, sample_user.id, first.id)
    second_open = await _open(client, sample_user.id, second.id)

    assert first_open.json()["message_id"] != second_open.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 2
    assert second_open.json()["views"][0]["params"]["suggestion"]["id"] == second.id


# --- guards -----------------------------------------------------------------


async def test_open_rejects_unknown_foreign_and_retired_suggestions(client, db, sample_user):
    missing = await _open(client, sample_user.id, "does-not-exist")
    assert missing.status_code == 404

    other = Suggestion(
        user_id="someone-else",
        type="task",
        body_text="Not yours",
        parsed_data={},
        status="pending",
    )
    retired = _task_suggestion(sample_user.id, type_="coaching_candidate")
    db.add_all([other, retired])
    await db.flush()

    foreign = await _open(client, sample_user.id, other.id)
    assert foreign.status_code == 404
    hidden = await _open(client, sample_user.id, retired.id)
    assert hidden.status_code == 404


async def test_open_rejects_resolved_check_back_and_expired_items(client, db, sample_user):
    resolved = _task_suggestion(sample_user.id, status="approved")
    check_back = _task_suggestion(
        sample_user.id,
        type_="coaching_check_back",
        parsed={"task_id": "t1", "due_at": "2026-10-20", "expires_at": "2099-01-01"},
    )
    expired = _task_suggestion(
        sample_user.id,
        type_="coaching_offer",
        parsed={"signal_kind": "plan_offer", "expires_at": "2020-01-01"},
    )
    db.add_all([resolved, check_back, expired])
    await db.flush()

    already = await _open(client, sample_user.id, resolved.id)
    assert already.status_code == 409
    assert already.json()["error"] == "already_resolved"

    opened = await _open(client, sample_user.id, check_back.id)
    assert opened.status_code == 409
    assert opened.json()["error"] == "open_a_check_back"

    stale = await _open(client, sample_user.id, expired.id)
    assert stale.status_code == 409
    assert stale.json()["error"] == "expired"


# --- auth surfaces ----------------------------------------------------------


async def test_open_accepts_a_paired_device_token(client, db, sample_user):
    device_token = await _pair_device(client, sample_user.id)
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    response = await _open(
        client,
        sample_user.id,
        suggestion.id,
        headers={"Authorization": f"Bearer {device_token}"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["views"][0]["component_id"] == OPEN_COMPONENT_ID


async def test_open_requires_auth(client, db, sample_user):
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()

    response = await client.post(f"/api/conversation/suggestions/{suggestion.id}/open")

    assert response.status_code == 401


# --- the Panel Set decides what "open" means --------------------------------


async def test_a_later_view_bearing_turn_closes_the_review_pane(client, db, sample_user):
    """Only the newest view-bearing assistant message is on screen.

    After a turn that renders another component (e.g. "show my tasks") the review
    Pane is gone, so re-opening must append a fresh seed message instead of
    early-returning one the Side Panel would never show.
    """
    suggestion = _task_suggestion(sample_user.id)
    db.add(suggestion)
    await db.flush()
    first = await _open(client, sample_user.id, suggestion.id)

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

    reopened = await _open(client, sample_user.id, suggestion.id)

    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["message_id"] != first.json()["message_id"]
    messages = await _messages(client, sample_user.id)
    assert len(messages) == 3
    assert messages[-1]["id"] == reopened.json()["message_id"]
    assert messages[-1]["view_references"][0]["component_id"] == OPEN_COMPONENT_ID

    # The new seed is now the active Panel Set, so an immediate re-tap reuses it.
    again = await _open(client, sample_user.id, suggestion.id)
    assert again.json()["message_id"] == reopened.json()["message_id"]
    assert len(await _messages(client, sample_user.id)) == 3


# --- a statement unlock need is never opened into a chat (#537, #543) ----------


async def test_a_statement_unlock_item_never_seeds_a_conversation(client, db, sample_user):
    item = Suggestion(
        user_id=sample_user.id,
        type="statement_unlock",
        body_text="Your date of birth: your SBI Card statement opens with it",
        parsed_data={
            "need": "fact",
            "key": "date_of_birth:",
            "field": "date_of_birth",
            "scope": None,
            "label": "Your date of birth",
            "statements": [],
            "still_locked": False,
            "resolved_by": None,
        },
    )
    db.add(item)
    await db.commit()

    opened = await _open(client, sample_user.id, item.id)
    assert opened.status_code == 409
    assert opened.json()["error"] == "answer_in_bell"
    assert await _messages(client, sample_user.id) == []

    approved = await client.post(
        f"/api/suggestions/{item.id}/approve", headers=_headers(sample_user.id)
    )
    assert approved.status_code == 409


async def test_a_retired_statement_password_item_is_not_found(client, db, sample_user):
    item = Suggestion(
        user_id=sample_user.id,
        type="finance_statement_password",  # pragma: allowlist secret
        body_text="Statement password needed: HDFC Regalia",
        parsed_data={"account_id": "acc-1", "account_name": "HDFC Regalia"},
    )
    db.add(item)
    await db.commit()

    opened = await _open(client, sample_user.id, item.id)
    assert opened.status_code == 404
    assert await _messages(client, sample_user.id) == []
