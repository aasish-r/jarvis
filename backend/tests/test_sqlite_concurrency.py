"""A streamed Assistant turn must not lock other SQLite writers out (#480, ADR-0063).

Runs against a file-backed SQLite in a temp dir (WAL is ignored for ``:memory:``)
built by the app's own ``make_engine``, so the connection pragmas are the real
ones. The turn writes through a tool, then waits on a slow model step; while it
waits, a second session must be able to commit within a second.
"""

import asyncio
import time

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk, ToolCall
from app.core.db import JarvisSession, make_engine
from app.core.models import Base, User
from app.domains.assistant_actions.models import AssistantAction
from app.domains.conversation.models import Message
from app.domains.tasks.models import Task


class SlowSecondStepLLM:
    """Step 1 calls ``tasks__create``; step 2 blocks until the test releases it."""

    def __init__(self):
        self.calls = 0
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        if self.calls == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name="tasks__create", arguments={"title": "Mine"})
            )
            return
        self.waiting.set()
        await self.release.wait()
        yield ChatChunk(text="Done.")


@pytest.fixture
async def file_engine(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'jarvis.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.mark.asyncio
async def test_every_connection_sets_wal_busy_timeout_and_normal_sync(file_engine):
    async with file_engine.connect() as conn:
        assert (await conn.execute(text("PRAGMA journal_mode"))).scalar() == "wal"
        assert (await conn.execute(text("PRAGMA busy_timeout"))).scalar() == 10_000
        # NORMAL is 1 (OFF 0, FULL 2).
        assert (await conn.execute(text("PRAGMA synchronous"))).scalar() == 1
        # Left off on purpose: orphan rows exist (#485).
        assert (await conn.execute(text("PRAGMA foreign_keys"))).scalar() == 0


@pytest.mark.asyncio
async def test_a_turn_waiting_on_the_model_does_not_lock_out_another_writer(file_engine):
    sessions = async_sessionmaker(file_engine, class_=JarvisSession, expire_on_commit=False)
    async with sessions() as setup:
        user = User(email="w@e.com", password_hash="x", name="W")
        setup.add(user)
        await setup.commit()
        user_id = user.id

    llm = SlowSecondStepLLM()

    async def run_turn():
        async with sessions() as turn_db:
            events = [
                event
                async for event in stream_turn(
                    turn_db, user_id, "add a task", llm, build_default_registry()
                )
            ]
            await turn_db.commit()
            return events

    turn = asyncio.create_task(run_turn())
    try:
        await asyncio.wait_for(llm.waiting.wait(), timeout=5)

        # The turn has written a task and is now inside a slow model call. A
        # second writer (a scheduler job, another tab) must get through quickly;
        # a short busy timeout makes a held lock fail fast instead of hanging.
        started = time.monotonic()
        async with sessions() as other:
            await other.execute(text("PRAGMA busy_timeout=1000"))
            other.add(Task(user_id=user_id, title="Theirs", status="confirmed"))
            await other.commit()
        assert time.monotonic() - started < 1.5
    finally:
        llm.release.set()
        events = await asyncio.wait_for(turn, timeout=10)

    assert events[-1].type == "done"
    async with sessions() as check:
        titles = sorted(
            (await check.execute(select(Task.title).where(Task.user_id == user_id))).scalars()
        )
        assert titles == ["Mine", "Theirs"]
        # The final persistence is unchanged: the reply is saved and the applied
        # action stays linked to it, so Undo still works from the message.
        reply = (
            await check.execute(select(Message).where(Message.role == "assistant"))
        ).scalar_one()
        assert reply.content == "Done."
        action = (await check.execute(select(AssistantAction))).scalar_one()
        assert action.message_id == reply.id
