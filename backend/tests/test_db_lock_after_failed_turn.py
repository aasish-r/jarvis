"""#569: a failed or cancelled streamed turn must never leave SQLite write-locked.

Runs against a real SQLite file (not ``:memory:``) with the app's own engine
factory and the real ``get_db`` lifecycle, so the write lock is real.
"""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.ai import telemetry
from app.ai.assistant import get_assistant_llm
from app.ai.llm import ChatChunk
from app.core import db as core_db
from app.core.auth.service import create_token
from app.core.models import Base, User
from app.main import app

BUSY_TIMEOUT_MS = 300


class TelemetryLLM:
    """A model that records telemetry through the scope the turn handed it."""

    def __init__(self, *, stall: bool = False):
        self.stall = stall

    def stream_chat(self, messages, system_prompt=None, tools=None):
        scope = telemetry.current_scope()

        async def gen():
            yield ChatChunk(text="Hi")
            await telemetry.record_llm_call(
                model="m", provider="p", latency_ms=1, status="ok", scope=scope
            )
            if self.stall:
                await asyncio.sleep(30)
            yield ChatChunk(text="!")

        return gen()


@pytest.fixture
async def file_db(tmp_path, monkeypatch):
    file_engine = core_db.make_engine(f"sqlite+aiosqlite:///{tmp_path / 'lock.db'}")
    async with file_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = core_db.async_sessionmaker(
        file_engine, class_=core_db.JarvisSession, expire_on_commit=False
    )
    monkeypatch.setattr(core_db, "async_session", sessions)
    async with sessions() as s:
        user = User(email="l@e.com", password_hash="x", name="L")
        s.add(user)
        await s.commit()
        user_id = user.id
    yield file_engine, sessions, user_id
    await file_engine.dispose()


async def _assert_other_writer_succeeds(file_engine) -> None:
    """A fresh raw connection (own busy timeout) can take the write lock."""
    import sqlite3

    path = file_engine.url.database

    def write() -> None:
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE users SET name = 'after' WHERE 1 = 1")
            conn.commit()
        finally:
            conn.close()

    await asyncio.to_thread(write)


async def _turn(user_id, llm, *, disconnect_after: float | None = None):
    app.dependency_overrides[get_assistant_llm] = lambda: llm
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    headers = {"Authorization": f"Bearer {create_token(user_id)}"}
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            call = c.post(
                "/api/conversation/turn", headers=headers, json={"message": "hi"}, timeout=10.0
            )
            if disconnect_after is None:
                await call
            else:
                task = asyncio.ensure_future(call)
                await asyncio.sleep(disconnect_after)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_failed_telemetry_flush_does_not_lock_the_database(file_db, monkeypatch):
    file_engine, _, user_id = file_db

    def bad_row(record):
        row = telemetry.LLMCall(purpose=None, model=None, latency_ms=0, status="ok")
        return row  # NOT NULL violations: the flush fails

    monkeypatch.setattr(telemetry, "_row", bad_row)
    await _turn(user_id, TelemetryLLM())
    await _assert_other_writer_succeeds(file_engine)


@pytest.mark.asyncio
async def test_telemetry_failure_does_not_fail_the_turn(file_db, monkeypatch):
    from sqlalchemy import select

    from app.domains.conversation.models import Message as ChatMessage

    file_engine, sessions, user_id = file_db
    monkeypatch.setattr(
        telemetry,
        "_row",
        lambda r: telemetry.LLMCall(purpose=None, model=None, latency_ms=0, status="ok"),
    )
    await _turn(user_id, TelemetryLLM())
    async with sessions() as s:
        rows = (await s.execute(select(ChatMessage.role, ChatMessage.content))).all()
    assert ("assistant", "Hi!") in [tuple(r) for r in rows]


@pytest.mark.asyncio
async def test_client_disconnect_mid_turn_does_not_lock_the_database(file_db):
    file_engine, _, user_id = file_db
    await _turn(user_id, TelemetryLLM(stall=True), disconnect_after=0.5)
    await _assert_other_writer_succeeds(file_engine)
    async with file_engine.connect() as conn:
        await conn.execute(text("select 1"))


@pytest.mark.asyncio
async def test_cancel_scope_during_session_cleanup_does_not_leave_a_write_lock(file_db):
    """Starlette's ``BaseHTTPMiddleware`` cancels the request inside an anyio scope.

    That cancellation is level-triggered: every await in ``get_db``'s cleanup
    (rollback, close, the pool's connection reset) raises again, so an unshielded
    cleanup abandons a pooled connection that still holds the write transaction.
    """
    import anyio

    file_engine, _, user_id = file_db
    with anyio.CancelScope() as scope:
        gen = core_db.get_db()
        session = await gen.__anext__()
        await session.execute(text("UPDATE users SET name = 'mid-turn'"))  # opens the write txn
        scope.cancel()
        with pytest.raises(BaseException):  # noqa: B017 - Cancelled or the turn's own error
            await gen.athrow(RuntimeError("turn failed"))
    await _assert_other_writer_succeeds(file_engine)
