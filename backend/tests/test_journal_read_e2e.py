"""The journal read end to end (#549 T6: AC4, AC7, AC10, AC13).

One owner's day, driven through the real trigger path: the journal ``PUT``
schedules the debounced read job, the job runs the real journal service and the
real reader (Capabilities, trust spine, hidden journal thread) against the test
database, and the page's own reads (``GET /api/journal/{day}/notes`` and
``GET /api/coaching/digest/prompts``) show the result. Only two seams are
replaced: the APScheduler instance (the job is captured and run in-line) and the
Assistant's model (scripted; no LLM call is made).
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from app.ai import assistant
from app.ai.llm import ChatChunk, ToolCall
from app.core import scheduler as scheduler_module
from app.core.models import User
from app.core.time import today as user_today
from app.domains.conversation.models import Conversation, Message
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.tasks.models import Task

EMAIL = "reader-e2e@example.com"


class ScriptedLLM:
    """The Assistant's model for one read: one scripted step per call, then a line."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        index = self.calls
        self.calls += 1
        chunks = self.steps[index] if index < len(self.steps) else [ChatChunk(text="Read.")]
        for chunk in chunks:
            yield chunk


def _call(name: str, **arguments) -> list[ChatChunk]:
    return [ChatChunk(tool_call=ToolCall(id=f"call-{name}", name=name, arguments=arguments))]


class _SameSession:
    """``async_session()`` for the job: the test's own session, left open."""

    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *exc):
        return False


class Day:
    """The owner's journal day, written and read through the app's own routes."""

    def __init__(self, client, headers, db, day, scheduler, monkeypatch):
        self.client = client
        self.headers = headers
        self.db = db
        self.day = day
        self.scheduler = scheduler
        self.monkeypatch = monkeypatch
        self.llm: ScriptedLLM | None = None

    async def write(self, text: str) -> None:
        res = await self.client.put(
            f"/api/journal/{self.day}", headers=self.headers, json={"text": text}
        )
        assert res.status_code == 200

    async def pause(self, llm: ScriptedLLM) -> None:
        """The writing pause: run the debounced job the last write scheduled."""
        self.llm = llm
        self.monkeypatch.setattr(assistant, "get_assistant_llm", lambda: llm)
        call = self.scheduler.add_job.call_args
        assert call is not None, "the write scheduled no read"
        assert call.kwargs["id"].startswith("journal_extract:")
        await call.args[0](**call.kwargs["kwargs"])

    async def notes(self) -> list[dict]:
        res = await self.client.get(f"/api/journal/{self.day}/notes", headers=self.headers)
        assert res.status_code == 200
        return res.json()["notes"]

    async def journal_prompts(self) -> list[dict]:
        res = await self.client.get(
            f"/api/coaching/digest/prompts?date={self.day}", headers=self.headers
        )
        assert res.status_code == 200
        return [p for p in res.json()["prompts"] if p["source"] == "journal"]


@pytest.fixture
async def page(client, db, monkeypatch):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": EMAIL,
            "password": "secret123",  # pragma: allowlist secret
            "name": "E",
        },
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = await db.scalar(select(User.id).where(User.email == EMAIL))
    fake_scheduler = MagicMock()
    monkeypatch.setattr(scheduler_module, "scheduler", fake_scheduler)
    monkeypatch.setattr("app.core.db.async_session", lambda: _SameSession(db))
    return Day(client, headers, db, await user_today(db, user_id), fake_scheduler, monkeypatch)


async def _user_messages(db) -> list[Message]:
    """Messages in any non-journal Conversation: the user's own transcript."""
    return list(
        (
            await db.scalars(
                select(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(Conversation.status != "journal")
            )
        ).all()
    )


RAN = "Ran 5k before lunch."
MUM = "Need to call Mum this weekend."
FLAT = "Felt oddly flat after the promotion news."
GYM = "Done with the gym admin task, delete it."


async def test_a_day_of_writing_read_end_to_end(page, client, db):
    saturday = page.day + timedelta(days=(5 - page.day.weekday()) % 7)
    sunday = saturday + timedelta(days=1)
    gym = await client.post(
        "/api/tasks", headers=page.headers, json={"title": "Gym admin", "priority": 3}
    )
    gym_id = gym.json()["id"]

    # --- First pause: a stated run, an unclear call, a reflective thread, a delete.
    await page.write("\n".join([RAN, MUM, FLAT, GYM]))
    await page.pause(
        ScriptedLLM(
            _call(
                "fitness__log_workout",
                log_type="run",
                value=5,
                unit="km",
                journal_source_line=RAN,
                journal_label="Logged a 5k run",
            ),
            _call(
                "journal__ask_owner",
                source_line=MUM,
                label="Call Mum: when?",
                choices=[
                    {
                        "id": "sat",
                        "label": "Saturday",
                        "tool": "tasks__create",
                        "arguments": {"title": "Call Mum", "due_date": saturday.isoformat()},
                    },
                    {
                        "id": "sun",
                        "label": "Sunday",
                        "tool": "tasks__create",
                        "arguments": {"title": "Call Mum", "due_date": sunday.isoformat()},
                    },
                ],
            ),
            _call("journal__add_prompt", question="What made the promotion news feel flat?"),
            _call("tasks__delete", task_id=gym_id, journal_source_line=GYM),
        )
    )

    # AC4: the run is logged at once; its note sits on its line with Undo.
    notes = {n["source_line"]: n for n in await page.notes()}
    assert set(notes) == {RAN, MUM, GYM}
    ran = notes[RAN]
    assert ran["state"] == "done" and ran["assistant_action_id"]
    [log] = (await db.scalars(select(PhysicalFitnessLog))).all()
    assert (ran["ref_type"], ran["ref_id"]) == ("fitness", log.id)
    # The unclear call waits with one-tap choices; nothing is created yet.
    assert notes[MUM]["state"] == "needs_ok"
    assert [c["id"] for c in notes[MUM]["choices"]] == ["sat", "sun", "leave"]
    assert not (await db.scalars(select(Task).where(Task.title == "Call Mum"))).all()
    # The destructive delete is staged by the trust spine, not applied.
    assert notes[GYM]["state"] == "needs_ok" and notes[GYM]["pending_action_id"]
    task = await db.get(Task, gym_id)
    await db.refresh(task)
    assert task.deleted_at is None
    # AC10: the reflective thread is a prompt on the page, not a note.
    [prompt] = await page.journal_prompts()
    assert prompt["question"] == "What made the promotion news feel flat?"

    # AC4 (Undo): the done note's Undo is the Conversation's own route.
    undo = await client.post(
        f"/api/conversation/actions/{ran['assistant_action_id']}/undo", headers=page.headers
    )
    assert undo.status_code == 200
    assert {n["source_line"]: n["state"] for n in await page.notes()}[RAN] == "undone"

    # Approving the staged delete from the margin applies it in the journal
    # thread and posts nothing into the Conversation.
    approve = await client.post(
        f"/api/conversation/pending-actions/{notes[GYM]['pending_action_id']}/approve",
        headers=page.headers,
    )
    assert approve.status_code == 200 and approve.json()["message_id"] is None
    await db.refresh(task)
    assert task.deleted_at is not None
    assert {n["source_line"]: n["state"] for n in await page.notes()}[GYM] == "resolved"

    # --- AC13: an unchanged entry makes no AI call and changes nothing.
    before = await page.notes()
    page.scheduler.add_job.reset_mock()
    await page.write("\n".join([RAN, MUM, FLAT, GYM]))
    assert page.scheduler.add_job.call_count == 0
    idle = ScriptedLLM()
    page.monkeypatch.setattr(assistant, "get_assistant_llm", lambda: idle)
    await scheduler_module._run_journal_extraction_job(
        (await db.scalar(select(User.id).where(User.email == EMAIL))), page.day
    )
    assert idle.calls == 0
    assert await page.notes() == before
    assert len(await page.journal_prompts()) == 1

    # --- Second pause: later writing settles the call and answers the prompt.
    await page.write(
        "\n".join(
            [
                RAN,
                MUM,
                "Sunday, after lunch.",
                FLAT,
                "I think I wanted the other team, not the title.",
                GYM,
            ]
        )
    )
    await page.pause(
        ScriptedLLM(
            _call("journal__settle_note", note_id=notes[MUM]["id"], choice_id="sun"),
            _call("journal__retire_prompt", prompt_id=prompt["id"]),
        )
    )

    # AC7: the open note is applied at this read and becomes done, with no tap.
    mum = {n["id"]: n for n in await page.notes()}[notes[MUM]["id"]]
    assert mum["state"] == "done" and mum["chosen_choice_id"] == "sun"
    assert mum["assistant_action_id"]
    [call_mum] = (await db.scalars(select(Task).where(Task.title == "Call Mum"))).all()
    assert call_mum.due_date == sunday
    assert (mum["ref_type"], mum["ref_id"]) == ("task", call_mum.id)
    # AC10: the answered question is gone from the prompts.
    assert await page.journal_prompts() == []

    # Calm: nothing the journal did reached the user's Conversation.
    assert [(m.role, m.content) for m in await _user_messages(db)] == []
    active = (await db.scalars(select(Conversation).where(Conversation.status == "active"))).all()
    assert list(active) == []
