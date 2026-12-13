"""A client that disconnects mid-turn must not leave SQLite locked (#570 FIX-E).

Production (staging, 13 Dec 2026): a streamed turn was cancelled through an anyio
cancel scope (Starlette's ``BaseHTTPMiddleware`` around ``/api/conversation/turn``)
while it was writing. anyio cancellation is level-triggered, so every cleanup
``await`` after it was cancelled too: the turn generator was never closed, the
request session was torn down while the turn still used it, the connection's
terminate was itself cancelled, and from then on every write failed with
"database is locked" until a restart.

These tests drive the real app as raw ASGI (so the client can disconnect, which
httpx's transport cannot do) against a file-backed SQLite built by the app's own
``make_engine``, then require the next write to commit promptly.
"""

import asyncio
import contextlib
import json
import logging
import time
from types import SimpleNamespace
from unittest.mock import patch

import anyio
import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.llm import ChatChunk, LiteLLMClient, ToolCall
from app.core import db as core_db
from app.core.db import JarvisSession, make_engine
from app.core.models import Base, User
from app.domains.conversation.auth import get_conversation_user
from app.domains.conversation.router import get_assistant_llm
from app.domains.tasks.models import Task
from app.main import app


class WriteThenHangLLM:
    """Step 1 creates a task (a write); step 2 never answers until cancelled."""

    def __init__(self):
        self.calls = 0
        self.waiting = asyncio.Event()

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        if self.calls == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name="tasks__create", arguments={"title": "Mine"})
            )
            return
        self.waiting.set()
        await asyncio.Event().wait()
        yield ChatChunk(text="never")


@pytest.fixture
async def file_sessions(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'jarvis.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, class_=JarvisSession, expire_on_commit=False)
    # The real ``get_db`` dependency, on the file engine.
    monkeypatch.setattr(core_db, "async_session", sessions)
    yield sessions
    app.dependency_overrides.clear()
    await engine.dispose()


def _turn_scope() -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},  # what uvicorn serves
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/conversation/turn",
        "raw_path": b"/api/conversation/turn",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"test"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }


def _receive_until(disconnected: asyncio.Event):
    body = json.dumps({"message": "hello"}).encode()
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await disconnected.wait()
        return {"type": "http.disconnect"}

    return receive


async def _commit_a_task(sessions, user_id: str, title: str) -> None:
    async with sessions() as other:
        await other.execute(text("PRAGMA busy_timeout=1000"))
        other.add(Task(user_id=user_id, title=title, status="confirmed"))
        await other.commit()


@pytest.mark.asyncio
async def test_a_client_disconnect_mid_turn_leaves_the_database_writable(file_sessions):
    async with file_sessions() as setup:
        user = User(email="d@e.com", password_hash="x", name="D")
        setup.add(user)
        await setup.commit()
        user_id = user.id

    llm = WriteThenHangLLM()
    app.dependency_overrides[get_conversation_user] = lambda: user
    app.dependency_overrides[get_assistant_llm] = lambda: llm

    disconnected = asyncio.Event()
    body = json.dumps({"message": "add a task"}).encode()
    sent: list[dict] = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},  # what uvicorn serves
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/conversation/turn",
        "raw_path": b"/api/conversation/turn",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"test"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }

    request = asyncio.create_task(app(scope, receive, send))
    await asyncio.wait_for(llm.waiting.wait(), timeout=5)
    # The turn has written a task and is waiting on the model: the client leaves.
    disconnected.set()
    with anyio.fail_after(5):
        await request

    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 200
    assert any(name == b"x-request-id" for name, _ in start["headers"])

    # The next writer gets the lock: nothing was left holding a transaction.
    with anyio.fail_after(5):
        await _commit_a_task(file_sessions, user_id, "Theirs")
    async with file_sessions() as check:
        titles = sorted(
            (await check.execute(select(Task.title).where(Task.user_id == user_id))).scalars()
        )
    # The turn's own write committed before the model call (ADR-0063).
    assert titles == ["Mine", "Theirs"]


def _reply_stream(*texts):
    async def gen():
        for piece in texts:
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content=piece, tool_calls=None))],
                usage=None,
            )
            await asyncio.sleep(0.01)
        await asyncio.Event().wait()  # the model is still streaming when the client leaves
        yield None

    return gen()


@pytest.mark.asyncio
async def test_a_disconnect_while_a_reply_streams_leaves_the_database_writable(
    file_sessions, caplog
):
    """The staging trace: the reply's telemetry flush is cancelled mid-write.

    The real ``LiteLLMClient`` records telemetry in the stream's ``finally`` on the
    turn session. The client leaves while a reply chunk is being sent, so the
    route's cleanup closes the turn generator inside the cancelled scope.
    """
    async with file_sessions() as setup:
        user = User(email="r@e.com", password_hash="x", name="R")
        setup.add(user)
        await setup.commit()
        user_id = user.id

    app.dependency_overrides[get_conversation_user] = lambda: user
    app.dependency_overrides[get_assistant_llm] = lambda: LiteLLMClient(
        model="deepseek/deepseek-chat",
        api_key="test-key",  # pragma: allowlist secret
    )
    disconnected = asyncio.Event()

    async def send(message):
        if message["type"] == "http.response.body" and b"text" in message.get("body", b""):
            disconnected.set()
            await asyncio.Event().wait()  # the socket is gone; the write never returns

    async def fake_acompletion(**kwargs):
        return _reply_stream("Hel", "lo")

    with patch("app.ai.llm.acompletion", side_effect=fake_acompletion):
        request = asyncio.create_task(app(_turn_scope(), _receive_until(disconnected), send))
        # The request finishes on its own; on staging its teardown hung on a
        # connection whose terminate had been cancelled.
        done, _ = await asyncio.wait({request}, timeout=3)
        assert request in done

    started = time.monotonic()
    with anyio.fail_after(5):
        await _commit_a_task(file_sessions, user_id, "Theirs")
    assert time.monotonic() - started < 1.5

    # No write or connection teardown was cut off halfway: that is what left
    # staging's connection holding the write lock.
    broken = [
        r
        for r in caplog.records
        if r.levelno >= logging.ERROR and r.name.startswith(("sqlalchemy", "app.ai.telemetry"))
    ]
    assert broken == []


@pytest.mark.asyncio
async def test_a_write_cancelled_mid_flush_does_not_lock_out_the_next_writer(file_sessions):
    """The narrow invariant: an anyio cancel landing inside a flush on the request session."""
    from contextlib import asynccontextmanager

    with anyio.CancelScope() as request_scope:
        async with asynccontextmanager(core_db.get_db)() as session:
            session.add(User(email="a@e.com", password_hash="x", name="A"))
            await session.flush()  # holds the write lock now
            request_scope.cancel()  # the client goes away
            session.add(User(email="b@e.com", password_hash="x", name="B"))
            await session.flush()  # interrupted, like the turn's telemetry flush
    assert request_scope.cancelled_caught

    with anyio.fail_after(5):
        async with file_sessions() as next_request:
            next_request.add(User(email="c@e.com", password_hash="x", name="C"))
            await next_request.commit()
            count = await next_request.scalar(select(func.count()).select_from(User))
    assert count == 1


@pytest.mark.asyncio
async def test_a_step_cancelled_mid_flush_is_rolled_back_not_committed(file_sessions, caplog):
    """Staging, 13 Dec 19:39:01: a client left a /turn stream while the turn's step
    was flushing. The route cancels that step and carries on (the step's
    CancelledError is expected), so ``get_db`` saw a normal exit and committed a
    session whose flush had failed: an unhandled ``PendingRollbackError`` whose
    "Original exception was:" was empty (a bare ``CancelledError``).
    """
    from contextlib import asynccontextmanager

    flushing = asyncio.Event()

    def statement_started(*_args) -> None:
        flushing.set()

    async with asynccontextmanager(core_db.get_db)() as session:
        session.add(User(email="a@e.com", password_hash="x", name="A"))
        await session.flush()
        engine = session.bind.sync_engine
        event.listen(engine, "before_cursor_execute", statement_started)
        try:

            async def step() -> None:
                session.add(User(email="b@e.com", password_hash="x", name="B"))
                await session.flush()

            # What turn_route's cleanup does when the client leaves mid-step.
            pending = asyncio.ensure_future(step())
            await asyncio.wait_for(flushing.wait(), timeout=5)
            pending.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pending
        finally:
            event.remove(engine, "before_cursor_execute", statement_started)
        assert not session.is_active  # the flush failed and took the transaction with it

    # The step in flight is lost, as the route intends; nothing half-written lands.
    with anyio.fail_after(5):
        await _commit_a_task(file_sessions, "someone", "Theirs")
    async with file_sessions() as check:
        assert await check.scalar(select(func.count()).select_from(User)) == 0
    assert any(
        r.name == "app.core.db" and r.levelno == logging.WARNING and "cancelled" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_a_flush_error_a_handler_swallowed_surfaces_as_itself(file_sessions):
    """Not as a ``PendingRollbackError`` that only repeats the original's message."""
    from contextlib import asynccontextmanager

    with pytest.raises(IntegrityError):
        async with asynccontextmanager(core_db.get_db)() as session:
            session.add(User(email="same@e.com", password_hash="x", name="A"))
            await session.flush()
            session.add(User(email="same@e.com", password_hash="x", name="B"))
            with contextlib.suppress(IntegrityError):
                await session.flush()

    async with file_sessions() as check:
        assert await check.scalar(select(func.count()).select_from(User)) == 0
