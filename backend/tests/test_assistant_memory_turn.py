"""A remembered fact anchors a one-off reminder (T5, #295).

This is the end-to-end shape of the user's example: Jarvis already knows the
maid's weekly schedule (the fact is in its system prompt), the user asks to be
reminded "when she comes", and the Assistant creates exactly one task on the
fact's next occurrence at the visit's local time — never a recurring series.
"""

from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.llm import ChatChunk, ToolCall
from app.domains.memory.models import Memory
from app.domains.memory.service import next_occurrence
from app.domains.notifications.models import Notification
from app.domains.tasks.models import Task

TZ = ZoneInfo("Asia/Kolkata")


class _ScriptedLLM:
    def __init__(self, steps: list[list[ChatChunk]]):
        self.steps = list(steps)
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        for chunk in self.steps.pop(0):
            yield chunk


@pytest.mark.asyncio
async def test_remind_me_when_she_comes_is_one_one_off_task_at_the_next_visit(db, sample_user):
    now = datetime.now(TZ)
    schedule = {"weekdays": [1, 4], "time": "10:00"}
    occurs = next_occurrence(schedule, now, TZ)
    assert occurs is not None
    db.add(
        Memory(
            user_id=sample_user.id,
            text="The maid comes Tuesdays and Fridays, around 10:00.",
            category="schedule",
            # Everywhere, so the fact is in the system prompt (ADR-0060); a Planning
            # fact would ride on a Planning tool's result instead.
            domain="everywhere",
            schedule=schedule,
        )
    )
    await db.flush()
    llm = _ScriptedLLM(
        [
            [
                ChatChunk(
                    tool_call=ToolCall(
                        id="call_1",
                        name="tasks__create",
                        arguments={
                            "title": "Ask the maid to do the bathrooms and the balcony",
                            "scheduled_date": occurs.date().isoformat(),
                            "scheduled_time": "10:00",
                        },
                    )
                )
            ],
            [ChatChunk(text="Done — I'll remind you when she comes next.")],
        ]
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "remind me to ask the maid to do the bathrooms when she comes", llm
        )
    ]

    assert events[-1].type == "done"
    # The turn was grounded in the remembered fact.
    assert "The maid comes Tuesdays and Fridays" in llm.system_prompts[0]

    tasks = list((await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars())
    assert len(tasks) == 1
    task = tasks[0]
    assert task.series_id is None, "a 'when she comes' ask must not create a recurring series"
    assert task.scheduled_date == occurs.date()
    assert task.scheduled_time == time(10, 0)

    reminders = [
        row
        for row in (await db.execute(select(Notification))).scalars()
        if row.kind == "task_reminder"
    ]
    assert len(reminders) == 1
    expected = datetime.combine(occurs.date(), time(10, 0), tzinfo=TZ).astimezone(UTC)
    assert reminders[0].send_at.replace(tzinfo=UTC) == expected
