"""The Assistant's two ways to end a slot (ADR-0064).

``planner.delete_slot`` removes a slot as if it never existed (any status,
including a done focus session logged by mistake and the running one); it is
staged for confirmation with a card that names the slot, and one slot undoes
through the hidden ``planner.restore_deleted_slot``. ``planner.cancel_slot``
records that a planned slot did not happen (a drop with a reason).

The tool-search tests replay the phrasing that failed in production: on
2026-12-15 "Delete this small focus session" ended in report_limitation because
the search never surfaced the delete tool.
"""

from datetime import UTC, datetime, timedelta
from datetime import date as date_type

import pytest

from app.ai import trust
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.planner import (
    CancelSlotInput,
    DeleteSlotInput,
    ShowDayInput,
)
from app.ai.tool_discovery import ToolDiscovery
from app.domains.planner import service as planner
from app.domains.planner.models import TimeBlock


def _registry():
    return build_default_registry()


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date_type.today())


async def _utc(db, user) -> None:
    user.timezone = "UTC"
    await db.flush()


async def _done_session(db, user, *, starts_at: datetime) -> TimeBlock:
    block = TimeBlock(
        user_id=user.id,
        title="Focus session",
        block_type="focus",
        life_area="personal",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=18),
        status="done",
    )
    db.add(block)
    await db.flush()
    return block


async def _run(db, user, name: str, params):
    return await _registry().get(name).run(_context(db, user), params)


async def _undo(db, user, result):
    undo = _registry().get(result.undo.capability)
    return await undo.run(_context(db, user), undo.input_schema.model_validate(result.undo.params))


def test_delete_is_destructive_restore_is_hidden_and_cancel_is_an_undoable_write():
    registry = _registry()

    assert registry.get("planner.delete_slot").permission_scope is PermissionScope.destructive
    restore = registry.get("planner.restore_deleted_slot")
    assert restore.hidden and restore.permission_scope is PermissionScope.write
    cancel = registry.get("planner.cancel_slot")
    assert cancel.permission_scope is PermissionScope.write and not cancel.hidden


async def test_deleting_a_done_session_stages_a_card_that_names_it(db, sample_user):
    await _utc(db, sample_user)
    block = await _done_session(db, sample_user, starts_at=datetime(2026, 12, 14, 11, 1))
    capability = _registry().get("planner.delete_slot")

    staged = await trust.execute(
        db,
        user_id=sample_user.id,
        conversation_id=None,
        capability=capability,
        params=DeleteSlotInput(block_id=block.id),
    )

    assert staged.outcome is trust.TrustOutcome.staged
    assert staged.pending.summary == (
        "Delete the focus session 'Focus session' (Mon 14 Dec, 11:01–11:19); it "
        "disappears from your day, focus stats and momentum"
    )
    assert staged.pending.items == [{"id": block.id, "label": "Focus session"}]
    # Staging writes nothing.
    assert (await planner.get_slot(db, sample_user.id, block.id)).status == "done"


async def test_a_delete_aimed_at_a_missing_slot_stages_nothing(db, sample_user):
    outcome = await trust.execute(
        db,
        user_id=sample_user.id,
        conversation_id=None,
        capability=_registry().get("planner.delete_slot"),
        params=DeleteSlotInput(block_id="missing"),
    )

    assert outcome.outcome is trust.TrustOutcome.noop
    assert "no longer exists" in outcome.message


async def test_approved_delete_removes_a_done_session_and_undo_restores_it(db, sample_user):
    await _utc(db, sample_user)
    day = date_type.today()
    block = await _done_session(
        db, sample_user, starts_at=datetime.combine(day, datetime.min.time()) + timedelta(hours=1)
    )

    result = await _run(db, sample_user, "planner.delete_slot", DeleteSlotInput(block_id=block.id))

    assert result.output == {
        "block_id": block.id,
        "title": "Focus session",
        "scope": "this",
        "was": "done",
    }
    shown = await _run(db, sample_user, "planner.show_day", ShowDayInput(date=day.isoformat()))
    assert shown.output["slots"] == []

    await _undo(db, sample_user, result)

    back = await planner.get_slot(db, sample_user.id, block.id)
    assert back.status == "done"


async def test_the_running_session_can_be_deleted(db, sample_user):
    block, _ = await planner.start_focus_session(db, sample_user.id)

    result = await _run(db, sample_user, "planner.delete_slot", DeleteSlotInput(block_id=block.id))

    assert result.output["was"] == "in_progress"
    assert await planner.get_running_focus(db, sample_user.id) is None
    await _undo(db, sample_user, result)
    assert (await planner.get_running_focus(db, sample_user.id)).id == block.id


async def test_a_series_delete_offers_no_undo(db, sample_user):
    await _utc(db, sample_user)
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    block = await planner.create_slot(
        db,
        sample_user.id,
        {
            "block_type": "meeting",
            "starts_at": start,
            "ends_at": start + timedelta(minutes=15),
            "title": "Standup",
            "recurrence": {"freq": "daily", "interval": 1},
        },
    )

    result = await _run(
        db, sample_user, "planner.delete_slot", DeleteSlotInput(block_id=block.id, scope="all")
    )

    assert result.output["scope"] == "all"
    assert result.undo is None
    assert await planner.get_slot(db, sample_user.id, block.id) is None


async def test_undo_of_a_repeating_create_removes_the_whole_series(db, sample_user):
    from app.ai.capabilities.planner import CreateSlotInput

    await _utc(db, sample_user)
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="meeting",
            starts_at=start,
            ends_at=start + timedelta(minutes=15),
            title="Standup",
            recurrence={"freq": "daily", "interval": 1},
        ),
    )

    assert created.undo.params == {"block_id": created.output["block_id"], "scope": "all"}
    await _undo(db, sample_user, created)

    for offset in range(3):
        day = start.date() + timedelta(days=offset)
        assert await planner.list_slots_for_day(db, sample_user.id, day) == []


async def test_cancel_slot_records_a_drop_and_undo_replans_it(db, sample_user):
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)
    block = await planner.create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": start,
            "ends_at": start + timedelta(hours=1),
            "source": "manual",
        },
    )

    result = await _run(
        db,
        sample_user,
        "planner.cancel_slot",
        CancelSlotInput(block_id=block.id, reason="Too tired"),
    )

    dropped = await planner.get_slot(db, sample_user.id, block.id)
    assert dropped.status == "cancelled"
    assert dropped.cancellation_reason == "Too tired"
    await _undo(db, sample_user, result)
    replanned = await planner.get_slot(db, sample_user.id, block.id)
    assert replanned.status == "planned"
    assert replanned.cancellation_reason is None


async def test_cancel_slot_refuses_a_done_session_and_points_at_delete(db, sample_user):
    block = await _done_session(db, sample_user, starts_at=datetime.now(UTC) - timedelta(hours=2))

    with pytest.raises(ValueError, match="search 'delete slot'"):
        await _run(db, sample_user, "planner.cancel_slot", CancelSlotInput(block_id=block.id))


@pytest.mark.parametrize(
    "query",
    [
        "delete focus session",
        "delete this focus session",
        "delete small focus session",
        "remove focus session",
        "delete session",
        "delete my 3pm slot",
        "delete slot",
        "delete block",
    ],
)
def test_a_delete_request_finds_the_delete_tool_first(query):
    payload = ToolDiscovery(_registry()).search({"query": query})

    assert payload["matches"][0]["tool"] == "planner__delete_slot"


@pytest.mark.parametrize("query", ["cancel slot", "drop slot"])
def test_a_drop_request_finds_the_cancel_tool_first(query):
    payload = ToolDiscovery(_registry()).search({"query": query})

    assert payload["matches"][0]["tool"] == "planner__cancel_slot"
