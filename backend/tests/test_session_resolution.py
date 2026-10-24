"""Session resolution as a conversation starter (issue #58).

Three seams:
- `planner.resolve_session` writes through the trust spine from the Pane action.
- `POST /api/conversation/session-resolution` seeds the assistant turn that
  renders `planner.sessionResolution` from the notification's `slot_id` (Android
  still uses it; the web deep link highlights the block instead, per ADR-0034).
- The `focus_checkin` notification deep-links to the planner's block
  (`?slot_id=<id>&action=resolve`), whose own tick/cancel controls resolve it
  (Android keys off kind + slot_id).
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.planner import ResolveSessionInput
from app.core.auth.service import create_token
from app.domains.planner.models import SessionFeedback, TimeBlock


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _block(user_id: str, *, block_type: str = "focus", status: str = "planned") -> TimeBlock:
    now = datetime.now(UTC)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type=block_type,
        source="manual",
        starts_at=now + timedelta(minutes=10),
        ends_at=now + timedelta(minutes=40),
        status=status,
    )


async def _invoke(client, user_id: str, *, action_id: str, params: dict):
    return await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(user_id),
        json={
            "component_id": "planner.sessionResolution",
            "action_id": action_id,
            "params": params,
        },
    )


def test_resolve_capability_is_an_allowlisted_write():
    capability = build_default_registry().get("planner.resolve_session")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.write
    assert capability.hidden is True


@pytest.mark.asyncio
async def test_resolve_capability_marks_done_and_records_feedback(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    capability = build_default_registry().get("planner.resolve_session")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        ResolveSessionInput(
            block_id=block.id,
            outcome="done",
            focus_rating=4,
            work_rating=5,
            note="locked in",
        ),
    )
    await db.refresh(block)

    assert block.status == "done"
    assert [view.component_id for view in result.views] == ["planner.sessionResolution"]
    payload = result.views[0].params
    assert payload["block"]["status"] == "done"
    assert payload["feedback"]["focus_rating"] == 4
    assert payload["feedback"]["work_rating"] == 5
    feedback = (
        (await db.execute(select(SessionFeedback).where(SessionFeedback.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert feedback.note == "locked in"


@pytest.mark.asyncio
async def test_session_resolution_payload_lists_the_slot_tasks(db, sample_user):
    """The check-in screen lists the slot's attached tasks (#141, mockup C1)."""
    from app.ai.capabilities.planner import build_session_resolution_payload
    from app.domains.tasks.models import Task

    block = _block(sample_user.id, block_type="task")
    task = Task(
        user_id=sample_user.id,
        title="Draft the outline",
        reference_number=1001,
        priority=2,
        life_area="work",
        status="confirmed",
    )
    block.tasks.append(task)
    db.add(block)
    await db.flush()

    payload = build_session_resolution_payload(block, None, ZoneInfo("Asia/Kolkata"))

    assert payload["block"]["tasks"] == [{"id": task.id, "title": "Draft the outline"}]


@pytest.mark.asyncio
async def test_session_resolution_payload_reports_the_users_local_time(db, sample_user):
    """The Pane slices `HH:MM` off the payload, so the payload must be local.

    A raw UTC instant read as a local wall clock shows the check-in time 05:30
    off — the same missing-conversion bug the Assistant hit on 2026-10-24.
    """
    from app.ai.capabilities.planner import build_session_resolution_payload

    block = _block(sample_user.id)
    block.tasks = []
    db.add(block)
    await db.flush()
    tz = ZoneInfo("Asia/Kolkata")

    payload = build_session_resolution_payload(block, None, tz)

    starts_at = block.starts_at.replace(tzinfo=UTC).astimezone(tz)
    ends_at = block.ends_at.replace(tzinfo=UTC).astimezone(tz)
    assert payload["block"]["starts_at"] == starts_at.strftime("%Y-%m-%dT%H:%M")
    assert payload["block"]["ends_at"] == ends_at.strftime("%Y-%m-%dT%H:%M")


@pytest.mark.asyncio
async def test_pane_action_resolves_a_session_through_the_trust_spine(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        action_id="resolve",
        params={
            "block_id": block.id,
            "focus_rating": 3,
            "work_rating": 4,
            "note": None,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "executed"
    assert [view["component_id"] for view in body["views"]] == ["planner.sessionResolution"]
    await db.refresh(block)
    assert block.status == "done"


@pytest.mark.asyncio
async def test_pane_action_rejects_unknown_params(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        action_id="resolve",
        params={"block_id": block.id, "focus_rating": 3, "bogus": True},
    )

    assert response.status_code == 422
    await db.refresh(block)
    assert block.status == "planned"


@pytest.mark.asyncio
async def test_seed_endpoint_creates_the_resolution_turn(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    response = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": block.id},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["message_id"]
    assert [view["component_id"] for view in body["views"]] == ["planner.sessionResolution"]
    assert body["views"][0]["params"]["block"]["id"] == block.id

    thread = await client.get("/api/conversation", headers=_headers(sample_user.id))
    messages = thread.json()["messages"]
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["view_references"][0]["component_id"] == "planner.sessionResolution"


@pytest.mark.asyncio
async def test_seed_endpoint_is_idempotent_for_the_same_slot(client, db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    first = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": block.id},
    )
    second = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": block.id},
    )

    assert first.json()["message_id"] == second.json()["message_id"]
    thread = await client.get("/api/conversation", headers=_headers(sample_user.id))
    assert len(thread.json()["messages"]) == 1


@pytest.mark.asyncio
async def test_seed_endpoint_rejects_a_foreign_or_nonresolvable_slot(client, db, sample_user):
    missing = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": "does-not-exist"},
    )
    assert missing.status_code == 404

    break_block = _block(sample_user.id, block_type="break")
    db.add(break_block)
    await db.flush()
    not_resolvable = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": break_block.id},
    )
    assert not_resolvable.status_code == 409

    running = _block(sample_user.id, status="in_progress")
    db.add(running)
    await db.flush()
    running_response = await client.post(
        "/api/conversation/session-resolution",
        headers=_headers(sample_user.id),
        json={"slot_id": running.id},
    )
    assert running_response.status_code == 409


@pytest.mark.asyncio
async def test_focus_checkin_notification_deep_links_to_the_resolution_sheet(db, sample_user):
    from app.domains.notifications.models import Notification
    from app.domains.planner.service import sync_slot_notifications

    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Write",
        block_type="focus",
        source="manual",
        starts_at=now + timedelta(minutes=20),
        ends_at=now + timedelta(minutes=50),
    )
    db.add(block)
    await db.flush()

    await sync_slot_notifications(db, block, now=now)

    rows = {
        row.kind: row.deep_link for row in (await db.execute(select(Notification))).scalars().all()
    }
    assert rows["focus_checkin"] == f"/planner?slot_id={block.id}&action=resolve"
    assert rows["slot_lead"] == f"/planner?slot_id={block.id}"
    assert rows["slot_start"] == f"/planner?slot_id={block.id}"
