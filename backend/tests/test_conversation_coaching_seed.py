"""Check-back seeding and the coaching bell over the device-token surface (#179).

The bell only pulls. Opening a check-back seeds a persisted, user-initiated
conversation message; the suggestion stays pending until it is answered or
expires. These tests pin the seed route's auth/idempotency/409 contract, the
ordered pending list over `GET /api/conversation`, and the fact that a
check-back is opened rather than approved.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.time import today as user_today
from app.domains.coaching.delivery_models import CoachingDeliveryEvent
from app.domains.conversation.service import append_message, get_or_create_active, list_messages
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

TODAY = datetime.now(UTC).date()


@pytest.fixture(autouse=True)
async def _pin_today_to_the_user_local_day(db, sample_user):
    """Pin module-level ``TODAY`` to the user-local day the routes read.

    ``datetime.now(UTC).date()`` is not the user's day (ADR-0008): just after
    local midnight the UTC date is still yesterday, and every date-relative
    fixture below would be off by one for a full half-hour. Derive the same
    user-local day the Clock gives the routes so UTC != local still passes.
    """
    global TODAY
    TODAY = await user_today(db, sample_user.id)
    yield


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _pair_device(client, user_id: str) -> str:
    headers = _headers(user_id)
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    return exchange.json()["token"]


async def _open_task(db, user_id: str) -> Task:
    task = Task(
        user_id=user_id,
        title="Run twice this week",
        due_date=TODAY - timedelta(days=1),
        status="confirmed",
    )
    db.add(task)
    await db.flush()
    return task


async def _check_back(db, user_id: str) -> tuple[Task, Suggestion]:
    task = await _open_task(db, user_id)
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, user_id, task, today=TODAY
    )
    assert suggestion is not None
    return task, suggestion


@pytest.mark.asyncio
async def test_seed_route_persists_the_question_and_keeps_the_item_pending(client, db, sample_user):
    _task, suggestion = await _check_back(db, sample_user.id)

    response = await client.post(
        f"/api/conversation/coaching/check-backs/{suggestion.id}/seed",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert body["message"] == suggestion.body_text
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(message.role, message.content) for message in messages] == [
        ("assistant", suggestion.body_text),
    ]
    assert message_id_matches(messages, body["message_id"])
    # Opening is not consuming: the bell item waits until answered or expired.
    assert suggestion.status == "pending"


def message_id_matches(messages, message_id: str) -> bool:
    return any(message.id == message_id for message in messages)


@pytest.mark.asyncio
async def test_seed_route_instruments_the_open(client, db, sample_user):
    task, suggestion = await _check_back(db, sample_user.id)

    response = await client.post(
        f"/api/conversation/coaching/check-backs/{suggestion.id}/seed",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    result = await db.execute(
        select(CoachingDeliveryEvent).where(CoachingDeliveryEvent.user_id == sample_user.id)
    )
    events = list(result.scalars().all())
    assert [(row.kind, row.event, row.ref_type, row.ref_id) for row in events] == [
        ("task_overdue", "opened", "task", task.id)
    ]


@pytest.mark.asyncio
async def test_seed_route_is_idempotent_for_the_same_check_back(client, db, sample_user):
    _task, suggestion = await _check_back(db, sample_user.id)
    url = f"/api/conversation/coaching/check-backs/{suggestion.id}/seed"

    first = await client.post(url, headers=_headers(sample_user.id))
    second = await client.post(url, headers=_headers(sample_user.id))

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["message_id"] == second.json()["message_id"]
    conversation = await get_or_create_active(db, sample_user.id)
    assert len(await list_messages(db, conversation.id)) == 1


@pytest.mark.asyncio
async def test_seed_route_does_not_reseed_after_the_thread_moves_on(client, db, sample_user):
    """The seeded question stays one message and one `opened` once the thread moved.

    Regression: the dedupe used to be "the last message is identical", so after
    the user replied (or any other turn), opening the same pending check-back
    again appended the question a second time and wrote a second `opened`
    delivery event.
    """
    _task, suggestion = await _check_back(db, sample_user.id)
    url = f"/api/conversation/coaching/check-backs/{suggestion.id}/seed"

    first = await client.post(url, headers=_headers(sample_user.id))
    assert first.status_code == 200
    conversation = await get_or_create_active(db, sample_user.id)
    await append_message(db, conversation.id, "user", "I ran twice, actually.")
    await append_message(db, conversation.id, "assistant", "Nice — noted.")
    await db.flush()

    second = await client.post(url, headers=_headers(sample_user.id))

    assert second.status_code == 200
    assert second.json()["message_id"] == first.json()["message_id"]
    messages = await list_messages(db, conversation.id)
    assert [message.content for message in messages].count(suggestion.body_text) == 1
    assert len(messages) == 3
    opened = await _opened_events(db, sample_user.id)
    assert len(opened) == 1


@pytest.mark.asyncio
async def test_seed_route_reseeds_a_cleared_conversation_but_counts_one_open(
    client, db, sample_user
):
    """A cleared thread gets the question once; the raise is still one `opened`.

    The conversation is the user's only place to read the question, so losing it
    must re-seed it. The delivery metric is per raise, so re-opening must not
    inflate `opened` even though a fresh message had to be appended.
    """
    _task, suggestion = await _check_back(db, sample_user.id)
    url = f"/api/conversation/coaching/check-backs/{suggestion.id}/seed"

    first = await client.post(url, headers=_headers(sample_user.id))
    assert first.status_code == 200
    cleared = await client.post("/api/conversation/clear", headers=_headers(sample_user.id))
    assert cleared.status_code == 200

    second = await client.post(url, headers=_headers(sample_user.id))

    assert second.status_code == 200
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(message.role, message.content) for message in messages] == [
        ("assistant", suggestion.body_text)
    ]
    opened = await _opened_events(db, sample_user.id)
    assert len(opened) == 1


@pytest.mark.asyncio
async def test_seed_route_counts_a_later_raise_of_the_same_task(client, db, sample_user):
    """An older raise's `opened` event must not silence a new raise of the task."""
    task, first_suggestion = await _check_back(db, sample_user.id)
    first_url = f"/api/conversation/coaching/check-backs/{first_suggestion.id}/seed"
    assert (await client.post(first_url, headers=_headers(sample_user.id))).status_code == 200

    first_suggestion.status = "dismissed"
    conversation = await get_or_create_active(db, sample_user.id)
    await append_message(db, conversation.id, "user", "I ran twice, actually.")
    await db.flush()
    second_suggestion = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, task, today=TODAY + timedelta(days=1)
    )
    assert second_suggestion is not None
    await db.refresh(first_suggestion)
    second_suggestion.created_at = first_suggestion.created_at + timedelta(days=1)
    await db.flush()

    second_url = f"/api/conversation/coaching/check-backs/{second_suggestion.id}/seed"
    response = await client.post(second_url, headers=_headers(sample_user.id))

    assert response.status_code == 200
    assert len(await _opened_events(db, sample_user.id)) == 2
    # The new raise is a new question in the thread: the old `opened` event did
    # not suppress it.
    messages = await list_messages(db, conversation.id)
    assert [message.content for message in messages].count(first_suggestion.body_text) == 2


async def _opened_events(db, user_id: str) -> list[CoachingDeliveryEvent]:
    result = await db.execute(
        select(CoachingDeliveryEvent).where(
            CoachingDeliveryEvent.user_id == user_id,
            CoachingDeliveryEvent.event == "opened",
        )
    )
    return list(result.scalars().all())


@pytest.mark.asyncio
async def test_seed_route_accepts_a_paired_device_token(client, db, sample_user):
    _task, suggestion = await _check_back(db, sample_user.id)
    token = await _pair_device(client, sample_user.id)

    response = await client.post(
        f"/api/conversation/coaching/check-backs/{suggestion.id}/seed",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_seed_route_rejects_unknown_wrong_type_and_resolved_items(client, db, sample_user):
    _task, suggestion = await _check_back(db, sample_user.id)
    url = f"/api/conversation/coaching/check-backs/{suggestion.id}/seed"

    missing = await client.post(
        "/api/conversation/coaching/check-backs/not-a-suggestion/seed",
        headers=_headers(sample_user.id),
    )
    assert missing.status_code == 404

    candidate = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_CANDIDATE,
        body_text="You wrote: “I should run more” — add this as a task?",
        parsed_data={"expires_at": TODAY.isoformat()},
    )
    db.add(candidate)
    await db.flush()
    wrong_type = await client.post(
        f"/api/conversation/coaching/check-backs/{candidate.id}/seed",
        headers=_headers(sample_user.id),
    )
    assert wrong_type.status_code == 409
    assert wrong_type.json()["error"] == "not_a_check_back"

    suggestion.status = "dismissed"
    await db.flush()
    dismissed = await client.post(url, headers=_headers(sample_user.id))
    assert dismissed.status_code == 409
    assert dismissed.json()["error"] == "already_resolved"


@pytest.mark.asyncio
async def test_seed_route_rejects_expired_check_backs_and_resolved_tasks(client, db, sample_user):
    task, suggestion = await _check_back(db, sample_user.id)
    url = f"/api/conversation/coaching/check-backs/{suggestion.id}/seed"

    task.status = "done"
    await db.flush()
    resolved = await client.post(url, headers=_headers(sample_user.id))
    assert resolved.status_code == 409
    assert resolved.json()["error"] == "already_resolved"

    _fresh_task, expired = await _check_back(db, sample_user.id)
    expired.parsed_data = {
        **expired.parsed_data,
        "expires_at": (TODAY - timedelta(days=1)).isoformat(),
    }
    await db.flush()
    stale = await client.post(
        f"/api/conversation/coaching/check-backs/{expired.id}/seed",
        headers=_headers(sample_user.id),
    )
    assert stale.status_code == 409
    assert stale.json()["error"] == "expired"


@pytest.mark.asyncio
async def test_check_back_approve_is_rejected_on_both_approve_surfaces(client, db, sample_user):
    _task, suggestion = await _check_back(db, sample_user.id)

    web = await client.post(
        f"/api/suggestions/{suggestion.id}/approve", headers=_headers(sample_user.id)
    )
    assert web.status_code == 409
    assert web.json()["error"] == "opened_not_approved"

    conversation = await client.post(
        f"/api/conversation/pending-actions/{suggestion.id}/approve",
        headers=_headers(sample_user.id),
    )
    assert conversation.status_code == 409
    assert conversation.json()["error"] == "opened_not_approved"
    assert suggestion.status == "pending"


@pytest.mark.asyncio
async def test_conversation_bell_lists_coaching_types_in_order_and_hides_expired(
    client, db, sample_user
):
    _task, check_back = await _check_back(db, sample_user.id)
    candidate = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_CANDIDATE,
        body_text="candidate",
        parsed_data={"expires_at": TODAY.isoformat()},
    )
    offer = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_OFFER,
        body_text="offer",
        parsed_data={"expires_at": TODAY.isoformat()},
    )
    expired = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_OFFER,
        body_text="expired offer",
        parsed_data={"expires_at": (TODAY - timedelta(days=1)).isoformat()},
    )
    plain = Suggestion(user_id=sample_user.id, type="task", body_text="plain", parsed_data={})
    db.add_all([candidate, offer, expired, plain])
    await db.flush()

    response = await client.get("/api/conversation", headers=_headers(sample_user.id))

    assert response.status_code == 200
    pending = response.json()["pending_suggestions"]
    assert [row["type"] for row in pending] == [
        coaching_suggestions.COACHING_CHECK_BACK,
        coaching_suggestions.COACHING_CANDIDATE,
        coaching_suggestions.COACHING_OFFER,
        "task",
    ]
    assert check_back.id == pending[0]["id"]
    assert all(row["id"] != expired.id for row in pending)
