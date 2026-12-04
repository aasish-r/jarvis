"""Seam 1: the agent turn with trust routing.

Drives `stream_turn` with a scripted model and the real Capability registry
against the real test database, asserting the observable effects: a reversible
write applies (and is undoable), and a destructive write stages a pending action
instead of executing. The approval/rejection/undo routes are exercised through
the HTTP client.
"""

from datetime import date

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app.ai import trust
from app.ai.assistant import _claims_data_change, stream_turn
from app.ai.capabilities import CapabilityRegistry, build_default_registry
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.domains.assistant_actions.models import AssistantAction, PendingAction
from app.domains.audit.models import AiAuditLog
from app.domains.tasks.models import Task
from app.domains.tasks.service import get_task, list_tasks


class ToolCallingLLM:
    """Scripted model: first step calls a Capability, second answers in prose."""

    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        if len(self.calls) == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="Done.")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _turn(db, user_id, llm):
    return [
        event
        async for event in stream_turn(db, user_id, "do the thing", llm, build_default_registry())
    ]


@pytest.mark.asyncio
async def test_turn_applies_a_reversible_write_and_records_it(db, sample_user):
    llm = ToolCallingLLM("tasks__create", {"title": "Ship ticket 25"})

    await _turn(db, sample_user.id, llm)

    tasks = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    assert [task.title for task in tasks] == ["Ship ticket 25"]

    audits = (
        (
            await db.execute(
                select(AiAuditLog).where(
                    AiAuditLog.user_id == sample_user.id,
                    AiAuditLog.action_type == "assistant_capability:tasks.create",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(audits) == 1

    actions = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(actions) == 1
    assert actions[0].capability_name == "tasks.create"
    assert actions[0].undo_capability_name == "tasks.delete"
    assert actions[0].status == "applied"


@pytest.mark.asyncio
async def test_turn_stages_a_destructive_write_instead_of_executing(db, sample_user):
    task = Task(user_id=sample_user.id, title="Delete me", status="confirmed")
    db.add(task)
    await db.flush()

    llm = ToolCallingLLM("tasks__delete", {"task_id": task.id})
    events = await _turn(db, sample_user.id, llm)

    still_there = await db.get(Task, task.id)
    assert still_there is not None
    assert still_there.title == "Delete me"

    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(pending) == 1
    assert pending[0].capability_name == "tasks.delete"

    confirmation = [e for e in events if e.type == "confirmation"]
    assert len(confirmation) == 1
    assert confirmation[0].view.component_id == "assistant.confirmation"
    assert confirmation[0].view.params["pending_action_id"] == pending[0].id


@pytest.mark.asyncio
async def test_destructive_confirmation_approval_executes_and_discards(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Delete through approval", status="confirmed")
    db.add(task)
    await db.flush()

    await _turn(db, sample_user.id, ToolCallingLLM("tasks__delete", {"task_id": task.id}))
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    # Soft delete: the row survives but leaves every read.
    deleted = await db.get(Task, task.id)
    assert deleted is not None
    assert deleted.deleted_at is not None
    assert await get_task(db, sample_user.id, task.id) is None
    # The answered row stays, marked approved, and can never be approved again.
    await db.refresh(pending)
    assert pending.resolution == "approved"
    again = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve",
        headers=_headers(sample_user.id),
    )
    assert again.status_code == 404

    # Approval records the undo exactly like an auto-applied write.
    actions = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(actions) == 1
    assert actions[0].capability_name == "tasks.delete"
    assert actions[0].undo_capability_name == "tasks.restore_deleted"
    assert actions[0].undo_params == {"task_ids": [task.id]}
    assert actions[0].message_id == response.json()["message_id"]


@pytest.mark.asyncio
async def test_approved_delete_can_be_undone(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Bring me back", status="confirmed")
    db.add(task)
    await db.flush()

    await _turn(db, sample_user.id, ToolCallingLLM("tasks__delete", {"task_id": task.id}))
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve",
        headers=_headers(sample_user.id),
    )
    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    restored = await get_task(db, sample_user.id, task.id)
    assert restored is not None
    assert restored.deleted_at is None
    await db.refresh(action)
    assert action.status == "undone"


@pytest.mark.asyncio
async def test_destructive_confirmation_rejection_discards(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Keep through rejection", status="confirmed")
    db.add(task)
    await db.flush()

    await _turn(db, sample_user.id, ToolCallingLLM("tasks__delete", {"task_id": task.id}))
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/reject",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    assert await db.get(Task, task.id) is not None
    await db.refresh(pending)
    assert pending.resolution == "rejected"


@pytest.mark.asyncio
async def test_undo_route_reverses_a_reversible_write(client, db, sample_user):
    await _turn(db, sample_user.id, ToolCallingLLM("tasks__create", {"title": "Undo me"}))
    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    response = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    # The undo of a create is a soft delete: the row survives with deleted_at set
    # but is gone from every read.
    rows = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].deleted_at is not None
    assert await list_tasks(db, sample_user.id) == []
    await db.refresh(action)
    assert action.status == "undone"


# --- Unbacked success claims -------------------------------------------------


class ScriptedLLM:
    """Scripted model: yields each turn's chunks in order, then repeats the last."""

    def __init__(self, *turns: list[ChatChunk]):
        self.turns = list(turns)
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append({"messages": list(messages), "tools": tools})
        turn = self.turns[min(len(self.calls) - 1, len(self.turns) - 1)]
        for chunk in turn:
            yield chunk


@pytest.mark.asyncio
async def test_unbacked_success_claim_is_retracted_and_corrected(db, sample_user):
    llm = ScriptedLLM(
        [ChatChunk(text="Logged your snack: mutter and samosa chaat.")],
        [ChatChunk(text="I couldn't save that without a portion size. How much did you have?")],
    )

    events = await _turn(db, sample_user.id, llm)

    assert any(event.type == "reset" for event in events)
    # The model was re-prompted with the retraction instruction.
    assert len(llm.calls) == 2
    correction = llm.calls[1]["messages"][-1]
    assert correction["role"] == "user"
    assert "nothing was saved" in correction["content"].lower()

    message = next(event.message for event in events if event.type == "done")
    assert "Logged your snack" not in message.content
    assert "couldn't save" in message.content
    # The fabricated write left nothing behind.
    actions = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert actions == []


@pytest.mark.asyncio
async def test_backed_success_claim_is_not_retracted(db, sample_user):
    llm = ScriptedLLM(
        [
            ChatChunk(
                tool_call=ToolCall(id="call_1", name="tasks__create", arguments={"title": "Real"})
            )
        ],
        [ChatChunk(text="Created the task.")],
    )

    events = await _turn(db, sample_user.id, llm)

    assert not any(event.type == "reset" for event in events)
    message = next(event.message for event in events if event.type == "done")
    assert message.content == "Created the task."
    tasks = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    assert [task.title for task in tasks] == ["Real"]


class _WriteInput(BaseModel):
    description: str


@typed_runner(_WriteInput)
async def _run_clarifying_write(
    context: CapabilityContext, params: _WriteInput
) -> CapabilityResult:
    """A write that declines to save for lack of detail, like a low-quality meal."""
    return CapabilityResult(
        output={"needs_clarification": True, "summary": f"Not saved — {params.description}"}
    )


_clarifying_write = Capability(
    name="test.write",
    description="Test-only write that always needs clarification.",
    input_schema=_WriteInput,
    permission_scope=PermissionScope.write,
    run=_run_clarifying_write,
)


@pytest.mark.asyncio
async def test_write_that_needs_clarification_does_not_back_a_claim(db, sample_user):
    registry = CapabilityRegistry([_clarifying_write])
    llm = ScriptedLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_1", name="test__write", arguments={"description": "samosa chaat"}
                )
            )
        ],
        [ChatChunk(text="Logged your snack: samosa chaat.")],
        [ChatChunk(text="I need a portion size before I can save that.")],
    )

    events = [
        event async for event in stream_turn(db, sample_user.id, "log samosa chaat", llm, registry)
    ]

    assert any(event.type == "reset" for event in events)
    message = next(event.message for event in events if event.type == "done")
    assert "Logged your snack" not in message.content


# --- The output_schema and typed-runner seams --------------------------------


class _NoInput(BaseModel):
    pass


class _NormalizedOutput(BaseModel):
    kept: str


@typed_runner(_NoInput)
async def _run_with_extra_output(context: CapabilityContext, params: _NoInput) -> CapabilityResult:
    return CapabilityResult(output={"kept": "yes", "extra": "dropped"})


def _test_capability(**kwargs) -> Capability:
    return Capability(
        name="test.output_schema",
        description="Test-only capability.",
        input_schema=_NoInput,
        permission_scope=PermissionScope.read,
        run=_run_with_extra_output,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_run_capability_normalizes_output_through_its_schema(db, sample_user):
    result = await trust.run_capability(
        db,
        user_id=sample_user.id,
        conversation_id=None,
        capability=_test_capability(output_schema=_NormalizedOutput),
        params=_NoInput(),
    )

    assert result.output == {"kept": "yes"}


@pytest.mark.asyncio
async def test_run_capability_keeps_raw_output_when_no_schema(db, sample_user):
    result = await trust.run_capability(
        db,
        user_id=sample_user.id,
        conversation_id=None,
        capability=_test_capability(),
        params=_NoInput(),
    )

    assert result.output == {"kept": "yes", "extra": "dropped"}


@pytest.mark.asyncio
async def test_typed_runner_rejects_a_mismatched_params_type():
    class _OtherInput(BaseModel):
        pass

    with pytest.raises(TypeError):
        await _test_capability().run(
            CapabilityContext(db=None, user_id="u", today=date.today()), _OtherInput()
        )


# --- Bulk actions through the trust spine (#109 / #110) ----------------------


async def _task_rows(db, sample_user):
    return (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()


async def _pending_rows(db, sample_user):
    """The user's open (unanswered) pending actions."""
    return (
        (
            await db.execute(
                select(PendingAction).where(
                    PendingAction.user_id == sample_user.id, PendingAction.resolution.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )


async def _assistant_actions(db, sample_user):
    return (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )


@pytest.mark.asyncio
async def test_turn_stages_one_bulk_delete_pending_with_count_and_criteria(db, sample_user):
    db.add_all(
        [
            Task(user_id=sample_user.id, title="A", status="confirmed", life_area="work"),
            Task(user_id=sample_user.id, title="B", status="confirmed", life_area="work"),
            Task(user_id=sample_user.id, title="C", status="confirmed", life_area="personal"),
        ]
    )
    await db.flush()

    llm = ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"})
    events = await _turn(db, sample_user.id, llm)

    # Nothing is deleted until the user confirms.
    assert len(await _task_rows(db, sample_user)) == 3
    pending = await _pending_rows(db, sample_user)
    assert len(pending) == 1
    assert pending[0].capability_name == "tasks.bulk_delete"
    assert "2" in pending[0].summary
    assert "work" in pending[0].summary

    confirmation = [e for e in events if e.type == "confirmation"]
    assert len(confirmation) == 1


@pytest.mark.asyncio
async def test_bulk_delete_confirmation_lists_the_affected_tasks(db, sample_user):
    a = Task(user_id=sample_user.id, title="A", status="confirmed", life_area="work")
    b = Task(user_id=sample_user.id, title="B", status="confirmed", life_area="work")
    c = Task(user_id=sample_user.id, title="C", status="confirmed", life_area="personal")
    db.add_all([a, b, c])
    await db.flush()

    events = await _turn(
        db, sample_user.id, ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"})
    )

    confirmation = next(e for e in events if e.type == "confirmation")
    items = confirmation.view.params["items"]
    assert {item["id"] for item in items} == {a.id, b.id}
    assert {item["label"] for item in items} == {"A", "B"}

    # The staged row persists the same list, so a refetched card re-renders it.
    pending = (await _pending_rows(db, sample_user))[0]
    assert {item["id"] for item in pending.items} == {a.id, b.id}
    assert {item["label"] for item in pending.items} == {"A", "B"}


@pytest.mark.asyncio
async def test_single_delete_confirmation_lists_the_task(db, sample_user):
    task = Task(user_id=sample_user.id, title="Delete me", status="confirmed")
    db.add(task)
    await db.flush()

    events = await _turn(db, sample_user.id, ToolCallingLLM("tasks__delete", {"task_id": task.id}))

    confirmation = next(e for e in events if e.type == "confirmation")
    assert confirmation.view.params["items"] == [{"id": task.id, "label": "Delete me"}]


@pytest.mark.asyncio
async def test_previewless_destructive_confirmation_carries_no_items(db, sample_user):
    # sleep.delete_log stages without a previewer: the additive field
    # must still be present and empty, so the card renders as before.
    events = await _turn(
        db,
        sample_user.id,
        ToolCallingLLM("sleep__delete_log", {"log_id": "nonexistent"}),
    )

    confirmation = next(e for e in events if e.type == "confirmation")
    assert confirmation.view.params["items"] == []
    pending = (await _pending_rows(db, sample_user))[0]
    assert pending.items == []


@pytest.mark.asyncio
async def test_approved_bulk_delete_soft_deletes_exactly_the_matches_and_offers_batch_undo(
    client, db, sample_user
):
    a = Task(user_id=sample_user.id, title="A", status="confirmed", life_area="work")
    b = Task(user_id=sample_user.id, title="B", status="confirmed", life_area="work")
    c = Task(user_id=sample_user.id, title="C", status="confirmed", life_area="personal")
    db.add_all([a, b, c])
    await db.flush()

    await _turn(db, sample_user.id, ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"}))
    pending = (await _pending_rows(db, sample_user))[0]

    response = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/approve",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    assert await get_task(db, sample_user.id, a.id) is None
    assert await get_task(db, sample_user.id, b.id) is None
    assert await get_task(db, sample_user.id, c.id) is not None

    action = (await _assistant_actions(db, sample_user))[0]
    assert action.capability_name == "tasks.bulk_delete"
    assert action.undo_capability_name == "tasks.restore_deleted"
    assert set(action.undo_params["task_ids"]) == {a.id, b.id}

    undo = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )
    assert undo.status_code == 200
    assert await get_task(db, sample_user.id, a.id) is not None
    assert await get_task(db, sample_user.id, b.id) is not None


@pytest.mark.asyncio
async def test_rejected_bulk_delete_leaves_every_task_untouched(client, db, sample_user):
    a = Task(user_id=sample_user.id, title="A", status="confirmed", life_area="work")
    db.add(a)
    await db.flush()

    await _turn(db, sample_user.id, ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"}))
    pending = (await _pending_rows(db, sample_user))[0]

    response = await client.post(
        f"/api/conversation/pending-actions/{pending.id}/reject",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    assert await get_task(db, sample_user.id, a.id) is not None
    assert await _pending_rows(db, sample_user) == []


@pytest.mark.asyncio
async def test_bulk_delete_with_no_matches_is_reported_not_staged(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Only", status="confirmed", life_area="personal"))
    await db.flush()

    llm = ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"})
    events = await _turn(db, sample_user.id, llm)

    assert [e for e in events if e.type == "confirmation"] == []
    assert await _pending_rows(db, sample_user) == []
    tool_messages = [m for m in llm.calls[-1]["messages"] if m.get("role") == "tool"]
    assert "no tasks" in tool_messages[-1]["content"].lower()


@pytest.mark.asyncio
async def test_bulk_delete_stages_a_confirmation_without_any_settings(db, sample_user):
    a = Task(user_id=sample_user.id, title="Keep", status="confirmed", life_area="work")
    db.add(a)
    await db.flush()

    llm = ToolCallingLLM("tasks__bulk_delete", {"life_area": "work"})
    events = await _turn(db, sample_user.id, llm)

    # Nothing is deleted and the action is staged for the user to approve.
    assert await get_task(db, sample_user.id, a.id) is not None
    pending = await _pending_rows(db, sample_user)
    assert len(pending) == 1
    assert pending[0].capability_name == "tasks.bulk_delete"
    assert len([e for e in events if e.type == "confirmation"]) == 1


@pytest.mark.asyncio
async def test_view_component_bulk_complete_invokes_through_the_action_path(
    client, db, sample_user
):
    a = Task(user_id=sample_user.id, title="A", status="confirmed")
    b = Task(user_id=sample_user.id, title="B", status="confirmed")
    db.add_all([a, b])
    await db.flush()

    response = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(sample_user.id),
        json={
            "component_id": "tasks.list",
            "action_id": "bulk_complete",
            "params": {"ids": [a.id, b.id]},
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"
    assert (await get_task(db, sample_user.id, a.id)).status == "done"
    assert (await get_task(db, sample_user.id, b.id)).status == "done"
    action = (await _assistant_actions(db, sample_user))[0]
    assert action.capability_name == "tasks.bulk_complete"
    assert action.undo_capability_name == "tasks.restore_batch"


@pytest.mark.asyncio
async def test_view_component_bulk_delete_stages_and_approves_through_the_action_path(
    client, db, sample_user
):
    a = Task(user_id=sample_user.id, title="A", status="confirmed")
    b = Task(user_id=sample_user.id, title="B", status="confirmed")
    db.add_all([a, b])
    await db.flush()

    response = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(sample_user.id),
        json={
            "component_id": "tasks.today",
            "action_id": "bulk_delete",
            "params": {"ids": [a.id, b.id]},
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert "2" in body["views"][0]["params"]["summary"]
    assert {item["id"] for item in body["views"][0]["params"]["items"]} == {a.id, b.id}
    assert await get_task(db, sample_user.id, a.id) is not None

    approve = await client.post(
        f"/api/conversation/pending-actions/{body['pending_action_id']}/approve",
        headers=_headers(sample_user.id),
    )
    assert approve.status_code == 200
    assert await get_task(db, sample_user.id, a.id) is None
    assert await get_task(db, sample_user.id, b.id) is None


@pytest.mark.asyncio
async def test_view_component_bulk_update_takes_flat_values_from_the_selection(
    client, db, sample_user
):
    a = Task(user_id=sample_user.id, title="A", status="confirmed", life_area="personal")
    b = Task(user_id=sample_user.id, title="B", status="confirmed", life_area="personal")
    db.add_all([a, b])
    await db.flush()

    response = await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(sample_user.id),
        json={
            "component_id": "tasks.board",
            "action_id": "bulk_update",
            "params": {"ids": [a.id, b.id], "set_priority": 1, "set_life_area": "work"},
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"
    for task_id in (a.id, b.id):
        updated = await get_task(db, sample_user.id, task_id)
        assert updated.priority == 1
        assert updated.life_area == "work"


# --- A prose report is an answer, not an unbacked claim (#557) ----------------


class _ReportInput(BaseModel):
    pass


@typed_runner(_ReportInput)
async def _run_report(context: CapabilityContext, params: _ReportInput) -> CapabilityResult:
    return CapabilityResult(output={"text": "Focused 45m of 2h. 3 of 4 blocks completed."})


_report = Capability(
    name="test.report",
    description="Test-only prose report.",
    input_schema=_ReportInput,
    permission_scope=PermissionScope.read,
    run=_run_report,
    reports=True,
)


@pytest.mark.asyncio
async def test_relaying_a_report_is_not_taken_for_an_unbacked_write(db, sample_user):
    registry = CapabilityRegistry([_report])
    answer = "You focused 45m of your 2h target, and completed 3 of 4 blocks; 5 pauses recorded."
    llm = ScriptedLLM(
        [ChatChunk(tool_call=ToolCall(id="call_1", name="test__report", arguments={}))],
        [ChatChunk(text=answer)],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "how was my focus this week?", llm, registry
        )
    ]

    assert not any(event.type == "reset" for event in events)
    assert len(llm.calls) == 2
    message = next(event.message for event in events if event.type == "done")
    assert message.content == answer


@pytest.mark.asyncio
async def test_a_report_does_not_cover_a_made_up_write_after_another_call(db, sample_user):
    """Any non-report call in the turn restores the check."""
    registry = CapabilityRegistry([_report, _clarifying_write])
    llm = ScriptedLLM(
        [ChatChunk(tool_call=ToolCall(id="call_1", name="test__report", arguments={}))],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_2", name="test__write", arguments={"description": "coffee"}
                )
            )
        ],
        [ChatChunk(text="Logged your coffee.")],
        [ChatChunk(text="I need a size before I can save that coffee.")],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "how was my focus, and log a coffee", llm, registry
        )
    ]

    assert any(event.type == "reset" for event in events)
    message = next(event.message for event in events if event.type == "done")
    assert "Logged your coffee" not in message.content


# --- The detector ignores negated and descriptive mentions (#561) -------------

_NOT_CLAIMS = [
    "Not yet, as far as the app can see. Your Money page shows no bills or planned costs, "
    "no income this month, and no salary recorded.",
    "I can't tell yet. Money doesn't have any bills, salary, or account balance recorded, "
    "so there's nothing to check against.",
    'I couldn\'t find a task called "Logged a 5k run," open or completed. '
    'I also searched for "5k" and "run" and got nothing.',
    "That rule is already saved under Planning: no calls on Sunday mornings, "
    "so I didn't add a duplicate.",
    "You haven't logged any focus time this week (Nov 30 to Dec 6).",
]

_REAL_CLAIMS = [
    "Logged your snack: mutter and samosa chaat.",
    "I've added milk to your shopping list.",
    "Done, I saved that note.",
    "Created the task 'Call Mum'.",
    # A pleasantry before the claim is not a negation of it.
    "No problem, I've added milk to your shopping list.",
    "No worries \u2014 logged your snack.",
]


@pytest.mark.parametrize("text", _NOT_CLAIMS)
def test_detector_ignores_negated_and_descriptive_mentions(text):
    assert not _claims_data_change(text)


@pytest.mark.parametrize("text", _REAL_CLAIMS)
def test_detector_catches_real_success_claims(text):
    assert _claims_data_change(text)


@pytest.mark.asyncio
async def test_a_finance_style_report_turn_is_not_reset(db, sample_user):
    registry = CapabilityRegistry([_report])
    answer = _NOT_CLAIMS[1]
    llm = ScriptedLLM(
        [ChatChunk(tool_call=ToolCall(id="call_1", name="test__report", arguments={}))],
        [ChatChunk(text=answer)],
    )
    events = [e async for e in stream_turn(db, sample_user.id, "can I afford it?", llm, registry)]
    assert not any(event.type == "reset" for event in events)
    assert next(e.message for e in events if e.type == "done").content == answer
