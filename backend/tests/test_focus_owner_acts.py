"""A focus change the owner makes in the app is the owner's act, not Jarvis's error (#579).

Phone, 14 Dec 2026: the session was finished on the top-bar chip, then "is a focus
session running?" got "I was wrong about that end time". The REST routes behind
the chip, the Focus page and the Android app now leave a hidden ``owner_act`` row
in the active Conversation; a chat capability leaves none.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.ai.assistant import (
    ASSISTANT_SYSTEM_PROMPT,
    UNBACKED_CLAIM_CORRECTION,
    _system_prompt_for,
)
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.planner import finish_focus_capability
from app.core.auth.service import create_token
from app.domains.conversation.models import ROLE_OWNER_ACT, Message
from app.domains.conversation.service import get_or_create_active
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import start_focus_session


def _h(user) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user.id)}"}


async def _acts(db, conversation_id: str) -> list[str]:
    rows = await db.scalars(
        select(Message.content).where(
            Message.conversation_id == conversation_id, Message.role == ROLE_OWNER_ACT
        )
    )
    return list(rows)


async def test_start_and_finish_each_record_one_owner_act(client, db, sample_user):
    conversation = await get_or_create_active(db, sample_user.id)
    started = await client.post("/api/planner/focus-sessions/start", headers=_h(sample_user))
    assert started.status_code == 200
    acts = await _acts(db, conversation.id)
    assert len(acts) == 1
    assert acts[0].startswith("[In the app] I started a focus session at ")

    slot_id = started.json()["id"]
    finished = await client.post(
        f"/api/planner/focus-sessions/{slot_id}/finish", headers=_h(sample_user)
    )
    assert finished.status_code == 200
    acts = await _acts(db, conversation.id)
    assert len(acts) == 2
    assert acts[1].startswith("[In the app] I finished the focus session at ")
    assert "(it began at " in acts[1]


async def test_a_second_start_while_running_records_nothing(client, db, sample_user):
    conversation = await get_or_create_active(db, sample_user.id)
    await client.post("/api/planner/focus-sessions/start", headers=_h(sample_user))
    again = await client.post("/api/planner/focus-sessions/start", headers=_h(sample_user))
    assert again.status_code == 409
    assert len(await _acts(db, conversation.id)) == 1


async def test_no_active_conversation_means_no_row_and_no_conversation(client, db, sample_user):
    started = await client.post("/api/planner/focus-sessions/start", headers=_h(sample_user))
    await client.post(
        f"/api/planner/focus-sessions/{started.json()['id']}/finish", headers=_h(sample_user)
    )
    assert await db.scalar(select(Message.id).where(Message.role == ROLE_OWNER_ACT)) is None
    from app.domains.conversation.service import get_active

    assert await get_active(db, sample_user.id) is None


async def test_cancelling_a_planned_focus_slot_records_an_owner_act(client, db, sample_user):
    conversation = await get_or_create_active(db, sample_user.id)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Write report",
        block_type="focus",
        source="manual",
        starts_at=datetime(2026, 12, 15, 9, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 15, 10, 0, tzinfo=UTC),
        status="planned",
    )
    db.add(block)
    await db.flush()
    response = await client.post(
        f"/api/planner/slots/{block.id}/cancel", headers=_h(sample_user), json={}
    )
    assert response.status_code == 200, response.text
    acts = await _acts(db, conversation.id)
    assert len(acts) == 1
    assert acts[0].startswith("[In the app] I cancelled the planned focus session at ")


async def test_the_chat_capability_path_records_nothing(db, sample_user):
    conversation = await get_or_create_active(db, sample_user.id)
    block, _ = await start_focus_session(db, sample_user.id)
    context = CapabilityContext(db=db, user_id=sample_user.id, today=datetime.now(UTC).date())
    result = await finish_focus_capability.run(
        context, finish_focus_capability.input_schema(block_id=block.id)
    )
    assert result.output["block_id"] == block.id
    assert await _acts(db, conversation.id) == []


async def test_owner_acts_stay_out_of_the_thread(client, db, sample_user):
    await get_or_create_active(db, sample_user.id)
    await client.post("/api/planner/focus-sessions/start", headers=_h(sample_user))
    thread = (await client.get("/api/conversation", headers=_h(sample_user))).json()["messages"]
    assert all(m["role"] != ROLE_OWNER_ACT for m in thread)


def test_clock_sentence_is_the_present_and_answers_plainly():
    prompt = _system_prompt_for(datetime(2026, 12, 14, 3, 40, tzinfo=UTC))
    assert "Right now, as this message arrives" in prompt
    assert "refreshed for every message" in prompt
    assert "answer plainly from it" in prompt
    assert "never say you have no clock" in prompt
    assert "never refer to a time you were given earlier" in prompt
    assert "Monday, December 14, 2026 at 03:40" in prompt


def test_clock_stays_after_memory_context_and_before_standing_context():
    prompt = _system_prompt_for(
        datetime(2026, 12, 14, 3, 40, tzinfo=UTC),
        "STANDING",
        memory_context="MEMORY",
    )
    assert (
        prompt.index("MEMORY")
        < prompt.index("Right now, as this message")
        < prompt.index("STANDING")
    )


def test_prompt_reports_changed_state_plainly_never_as_self_correction():
    assert "assume the user or the passage of time changed it" in ASSISTANT_SYSTEM_PROMPT
    assert "No focus session is running; it ended at 03:42." in ASSISTANT_SYSTEM_PROMPT
    assert "'as I told you earlier' or 'correction'" in ASSISTANT_SYSTEM_PROMPT
    assert "'as I told you earlier'" in UNBACKED_CLAIM_CORRECTION
    assert "never call an earlier reply wrong" in UNBACKED_CLAIM_CORRECTION or (
        "never call an " in UNBACKED_CLAIM_CORRECTION
    )
