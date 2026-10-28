"""LLM call telemetry (issue #304, T5).

One ``ai_llm_calls`` row per model call made through the LLM seam: purpose,
model/provider, LiteLLM-reported token usage (NULL when absent, never guessed),
latency, step, status. Failures are recorded too, and prompt/response content is
never stored. The scope is the enable switch and supplies the transaction, so a
call outside a scope writes nothing.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select

from alembic import command
from app.ai import telemetry
from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.llm import LiteLLMClient
from app.core.models import LLMCall
from app.domains.conversation.service import get_or_create_active, list_messages


class RecordingSink:
    """Collects records in memory instead of writing them to a database."""

    def __init__(self):
        self.records: list[telemetry.LLMCallRecord] = []

    def __call__(self, record: telemetry.LLMCallRecord) -> None:
        self.records.append(record)


def _usage(prompt_tokens=11, completion_tokens=7):
    return SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)


def _completion(content="hello", usage=None, tool_calls=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def _chunk(text=None, tool_calls=None, usage=None):
    delta = SimpleNamespace(content=text, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=usage)


def _tool_call_fragment(name, arguments="{}", call_id="call_1", index=0):
    return SimpleNamespace(
        index=index,
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _stream(*chunks):
    async def gen():
        for chunk in chunks:
            yield chunk

    return gen()


def _client(model="deepseek/deepseek-chat"):
    return LiteLLMClient(model=model, api_key="test-key")  # pragma: allowlist secret


# --- complete / complete_tool_call -----------------------------------------


async def test_complete_records_one_row_with_reported_usage():
    client = _client()
    sink = RecordingSink()

    with (
        telemetry.llm_call_scope("extraction", sink=sink),
        patch("app.ai.llm.acompletion", return_value=_completion(usage=_usage())),
    ):
        assert await client.complete("Say hello") == "hello"

    assert len(sink.records) == 1
    record = sink.records[0]
    assert record.purpose == "extraction"
    assert record.status == telemetry.STATUS_OK
    assert record.model == "deepseek/deepseek-chat"
    assert record.provider == "deepseek"
    assert (record.input_tokens, record.output_tokens) == (11, 7)
    assert record.latency_ms >= 0
    assert record.error_class is None


async def test_complete_records_null_tokens_when_usage_is_absent():
    client = _client()
    sink = RecordingSink()

    with (
        telemetry.llm_call_scope("task_similarity", sink=sink),
        patch("app.ai.llm.acompletion", return_value=_completion(usage=None)),
    ):
        await client.complete("anything")

    assert len(sink.records) == 1
    # NULL, never a guessed number.
    assert sink.records[0].input_tokens is None
    assert sink.records[0].output_tokens is None


async def test_complete_records_a_failed_call_then_reraises():
    client = _client()
    sink = RecordingSink()

    with (
        telemetry.llm_call_scope("weekly_plan", sink=sink),
        patch("app.ai.llm.acompletion", side_effect=RuntimeError("model down")),
        pytest.raises(RuntimeError),
    ):
        await client.complete("anything")

    assert len(sink.records) == 1
    record = sink.records[0]
    assert record.status == telemetry.STATUS_ERROR
    assert record.error_class == "RuntimeError"
    assert record.input_tokens is None


async def test_the_task_similarity_judge_records_its_purpose_and_latency(db, sample_user):
    """The ADR-0039 duplicate judge is a measured call on the cheap tier (#313).

    The judge runs inside the turn's scope but labels itself ``task_similarity``,
    keeping the ambient linkage (here the sink), so its latency/tokens are
    attributable without a second telemetry seam.
    """
    from app.ai.task_similarity import find_similar_tasks
    from app.domains.tasks.models import Task

    db.add(Task(user_id=sample_user.id, title="Finalise maid", status="confirmed"))
    await db.flush()

    sink = RecordingSink()
    judge = _client(model="deepseek/deepseek-chat")
    response = _completion(content=json.dumps({"matches": []}), usage=_usage())

    with (
        telemetry.llm_call_scope("assistant_turn", user_id=sample_user.id, sink=sink),
        patch("app.ai.llm.acompletion", return_value=response),
    ):
        assert await find_similar_tasks(db, sample_user.id, title="Finalise maid", llm=judge) == []

    assert len(sink.records) == 1
    record = sink.records[0]
    assert record.purpose == telemetry.PURPOSE_TASK_SIMILARITY
    assert record.model == "deepseek/deepseek-chat"
    assert record.user_id == sample_user.id
    assert (record.input_tokens, record.output_tokens) == (11, 7)
    assert record.latency_ms >= 0


async def test_complete_tool_call_records_one_row():
    client = _client()
    sink = RecordingSink()
    function = SimpleNamespace(name="tasks__list", arguments='{"status": "open"}')
    response = _completion(
        content=None,
        usage=_usage(prompt_tokens=21, completion_tokens=5),
        tool_calls=[SimpleNamespace(id="call_1", function=function)],
    )

    with (
        telemetry.llm_call_scope("tool_parse", sink=sink),
        patch("app.ai.llm.acompletion", return_value=response),
    ):
        call = await client.complete_tool_call("parse this", [{"type": "function"}])

    assert call is not None and call.name == "tasks__list"
    assert len(sink.records) == 1
    assert (sink.records[0].input_tokens, sink.records[0].output_tokens) == (21, 5)


# --- stream_chat -----------------------------------------------------------


async def test_stream_chat_records_a_single_row_for_the_whole_stream():
    client = _client()
    sink = RecordingSink()

    with (
        telemetry.llm_call_scope("assistant_turn", sink=sink),
        patch(
            "app.ai.llm.acompletion",
            return_value=_stream(
                _chunk("hel"),
                _chunk("lo"),
                _chunk(usage=_usage(prompt_tokens=40, completion_tokens=2)),
            ),
        ),
    ):
        chunks = [chunk async for chunk in client.stream_chat([{"role": "user"}])]

    assert "".join(chunk.text for chunk in chunks) == "hello"
    assert len(sink.records) == 1
    record = sink.records[0]
    assert record.status == telemetry.STATUS_OK
    assert (record.input_tokens, record.output_tokens) == (40, 2)


async def test_stream_chat_records_a_failure_that_breaks_mid_stream():
    client = _client()
    sink = RecordingSink()

    async def broken():
        yield _chunk("partial")
        raise RuntimeError("stream dropped")

    with (
        telemetry.llm_call_scope("assistant_turn", sink=sink),
        patch("app.ai.llm.acompletion", return_value=broken()),
        pytest.raises(RuntimeError),
    ):
        async for _ in client.stream_chat([{"role": "user"}]):
            pass

    assert len(sink.records) == 1
    assert sink.records[0].status == telemetry.STATUS_ERROR
    assert sink.records[0].error_class == "RuntimeError"


# --- Scope semantics -------------------------------------------------------


def test_scope_is_reset_on_exit():
    assert telemetry.current_scope() is None
    with telemetry.llm_call_scope("reflection", step_index=3) as scope:
        assert telemetry.current_scope() is scope
        assert scope.purpose == "reflection"
        assert scope.step_index == 3
    assert telemetry.current_scope() is None


async def test_a_call_outside_a_scope_writes_nothing(db):
    client = _client()

    with patch("app.ai.llm.acompletion", return_value=_completion(usage=_usage())):
        await client.complete("unmeasured")

    rows = (await db.execute(select(LLMCall))).scalars().all()
    assert rows == []


async def test_a_scoped_call_persists_through_the_turn_session(db, sample_user):
    client = _client()

    with (
        telemetry.llm_call_scope("reflection", user_id=sample_user.id, step_index=2, session=db),
        patch("app.ai.llm.acompletion", return_value=_completion(usage=_usage())),
    ):
        await client.complete("persist me")

    rows = (await db.execute(select(LLMCall))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.purpose == "reflection"
    assert row.user_id == sample_user.id
    assert row.step_index == 2
    assert (row.input_tokens, row.output_tokens) == (11, 7)
    assert row.status == "ok"


# --- Privacy ---------------------------------------------------------------


async def test_no_prompt_or_response_content_is_stored(db, sample_user):
    client = _client()
    prompt_secret = "PROMPT-SECRET-9931"  # pragma: allowlist secret
    response_secret = "RESPONSE-SECRET-4412"  # pragma: allowlist secret

    with (
        telemetry.llm_call_scope("extraction", user_id=sample_user.id, session=db),
        patch(
            "app.ai.llm.acompletion",
            return_value=_completion(content=response_secret, usage=_usage()),
        ),
    ):
        await client.complete(prompt_secret)

    row = (await db.execute(select(LLMCall))).scalars().one()
    stored = " ".join(
        str(value) for value in vars(row).values() if not value.__class__.__name__.startswith("_")
    )
    assert prompt_secret not in stored
    assert response_secret not in stored
    # The schema itself cannot hold content: pin the column set.
    assert set(LLMCall.__table__.columns.keys()) == {
        "id",
        "user_id",
        "conversation_id",
        "message_id",
        "purpose",
        "model",
        "provider",
        "input_tokens",
        "output_tokens",
        "latency_ms",
        "step_index",
        "tool_name",
        "status",
        "error_class",
        "created_at",
    }
    assert not set(LLMCall.__table__.columns.keys()) & {
        "prompt",
        "response",
        "content",
        "messages",
        "completion",
    }


# --- Assistant turn integration -------------------------------------------


async def test_an_assistant_turn_records_one_row_per_model_step(db, sample_user):
    client = _client()
    responses = [
        # Step 1: request the task list (a core tool, executed normally).
        _stream(
            _chunk(tool_calls=[_tool_call_fragment("tasks__list")]),
            _chunk(usage=_usage(prompt_tokens=500, completion_tokens=20)),
        ),
        # Step 2: answer in prose.
        _stream(
            _chunk("You have no open tasks."),
            _chunk(usage=_usage(prompt_tokens=600, completion_tokens=8)),
        ),
    ]

    async def fake_acompletion(**kwargs):
        return responses.pop(0)

    with patch("app.ai.llm.acompletion", side_effect=fake_acompletion):
        events = [
            event
            async for event in stream_turn(
                db, sample_user.id, "show my tasks", client, build_default_registry()
            )
        ]

    assert events[-1].type == "done"
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    user_message = next(message for message in messages if message.role == "user")

    rows = (await db.execute(select(LLMCall).order_by(LLMCall.step_index))).scalars().all()
    assert len(rows) == 2
    assert [row.step_index for row in rows] == [1, 2]
    assert {row.purpose for row in rows} == {telemetry.PURPOSE_ASSISTANT_TURN}
    assert {row.user_id for row in rows} == {sample_user.id}
    assert {row.conversation_id for row in rows} == {conversation.id}
    assert {row.message_id for row in rows} == {user_message.id}
    assert [row.status for row in rows] == ["ok", "ok"]
    assert (rows[0].input_tokens, rows[0].output_tokens) == (500, 20)
    assert (rows[1].input_tokens, rows[1].output_tokens) == (600, 8)


# --- Retention -------------------------------------------------------------


async def test_purge_deletes_only_calls_older_than_the_retention_window(db, sample_user):
    now = datetime.now(UTC)
    old = LLMCall(
        user_id=sample_user.id,
        purpose="extraction",
        model="test-model",
        latency_ms=100,
        status="ok",
        created_at=now - timedelta(days=telemetry.LLM_CALL_RETENTION_DAYS + 1),
    )
    fresh = LLMCall(
        user_id=sample_user.id,
        purpose="extraction",
        model="test-model",
        latency_ms=100,
        status="ok",
        created_at=now - timedelta(days=1),
    )
    db.add_all([old, fresh])
    await db.flush()

    purged = await telemetry.purge_old_llm_calls(db)

    assert purged == 1
    remaining = (await db.execute(select(LLMCall))).scalars().all()
    assert [row.id for row in remaining] == [fresh.id]


# --- Migration -------------------------------------------------------------


def test_ai_llm_calls_migration_round_trips(tmp_path):
    backend_dir = Path(__file__).parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "telemetry.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    # One head: this migration must not fork the chain.
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1

    command.upgrade(config, "head")
    upgraded = inspect(create_engine(f"sqlite:///{database_path}"))
    assert "ai_llm_calls" in upgraded.get_table_names()
    columns = {column["name"] for column in upgraded.get_columns("ai_llm_calls")}
    assert columns == {
        "id",
        "user_id",
        "conversation_id",
        "message_id",
        "purpose",
        "model",
        "provider",
        "input_tokens",
        "output_tokens",
        "latency_ms",
        "step_index",
        "tool_name",
        "status",
        "error_class",
        "created_at",
    }

    command.downgrade(config, "2026_10_28_journal_extraction_receipts")
    downgraded = inspect(create_engine(f"sqlite:///{database_path}"))
    assert "ai_llm_calls" not in downgraded.get_table_names()
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


async def test_the_sse_turn_route_records_telemetry_across_streaming_tasks(client, db, sample_user):
    """Regression: SSE steps run in fresh task contexts.

    The route pulls each event through a new ``asyncio`` task, so a contextvar
    read at recording time is empty (and resetting it raises). The scope is
    captured when the stream is created instead, so both steps still record.
    """
    from app.ai.assistant import get_assistant_llm
    from app.core.auth.service import create_token
    from app.main import app

    responses = [
        _stream(
            _chunk(tool_calls=[_tool_call_fragment("tasks__list")]),
            _chunk(usage=_usage(prompt_tokens=10, completion_tokens=2)),
        ),
        _stream(
            _chunk("Nothing open."),
            _chunk(usage=_usage(prompt_tokens=20, completion_tokens=3)),
        ),
    ]

    async def fake_acompletion(**kwargs):
        return responses.pop(0)

    app.dependency_overrides[get_assistant_llm] = lambda: _client()
    with patch("app.ai.llm.acompletion", side_effect=fake_acompletion):
        response = await client.post(
            "/api/conversation/turn",
            headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
            json={"message": "show my tasks"},
        )

    assert response.status_code == 200
    assert "event: done" in response.text
    rows = (await db.execute(select(LLMCall).order_by(LLMCall.step_index))).scalars().all()
    assert [row.step_index for row in rows] == [1, 2]
    assert all(row.purpose == telemetry.PURPOSE_ASSISTANT_TURN for row in rows)
    assert (rows[0].input_tokens, rows[0].output_tokens) == (10, 2)


async def test_a_system_call_records_a_null_user(db):
    """Background work has no user in scope: the row is still recorded, unscoped."""
    client = _client()

    with (
        telemetry.llm_call_scope("reflection", session=db),
        patch("app.ai.llm.acompletion", return_value=_completion(usage=_usage())),
    ):
        await client.complete("summarise the week")

    row = (await db.execute(select(LLMCall))).scalars().one()
    assert row.user_id is None
    assert row.conversation_id is None
    assert row.message_id is None
    assert row.purpose == "reflection"
