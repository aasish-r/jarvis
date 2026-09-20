"""Limitation capture: auto-merge, counter, and developer review surface.

Seam 1 drives a full Assistant turn with a scripted model and asserts the
persisted Limitation rows. The review API and the deterministic similarity
helper are covered directly.
"""

from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from app.ai.assistant import run_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.limitations import ReportLimitationInput
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.domains.conversation.service import get_or_create_active, list_messages
from app.domains.limitations.service import (
    close_limitation,
    list_limitations,
    record_limitation,
)
from app.domains.limitations.similarity import (
    intent_similarity,
    normalize_capability_key,
    normalize_intent,
)

LIMITATION_TOOL = "assistant__report_limitation"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


class ReportingLLM:
    """Scripted model: reports an unmet intent, then answers the user in prose."""

    def __init__(self, intent: str, capability_key: str | None = None):
        self.intent = intent
        self.capability_key = capability_key
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        if self.calls == 1:
            arguments: dict = {"intent": self.intent}
            if self.capability_key:
                arguments["capability_key"] = self.capability_key
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=LIMITATION_TOOL, arguments=arguments)
            )
        else:
            yield ChatChunk(text="I can't do that yet, but I've noted it for review.")


class UnknownToolLLM:
    """Scripted model: reaches for a Capability that does not exist."""

    def __init__(self, tool_name: str):
        self.tool_name = tool_name
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        if self.calls == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments={"meal": "salad"})
            )
        else:
            yield ChatChunk(text="I can't log meals yet.")


# --- Similarity (deterministic and local) ------------------------------------


def test_normalize_intent_drops_filler_words_and_punctuation():
    assert normalize_intent("Please, log a meal for me!") == "log meal"


def test_normalize_capability_key_preserves_namespace():
    assert normalize_capability_key("Nutrition.Log  Meal") == "nutrition.log_meal"
    assert normalize_capability_key(None) is None


def test_intent_similarity_scores_near_duplicates_high():
    same = "log meal conversation"
    assert intent_similarity(same, same) == 1.0
    assert intent_similarity(same, "log meal conversation") >= 0.8
    assert intent_similarity(same, "play a podcast") < 0.8


# --- Seam 1: the agent turn --------------------------------------------------


@pytest.mark.asyncio
async def test_turn_records_exactly_one_limitation_for_an_unmet_request(db, sample_user):
    llm = ReportingLLM("log a meal from the conversation", "nutrition.log_meal")

    await run_turn(db, sample_user.id, "log my lunch", llm)

    limitations = await list_limitations(db, sample_user.id)
    assert len(limitations) == 1
    limitation = limitations[0]
    assert limitation.intent == "log a meal from the conversation"
    assert limitation.capability_key == "nutrition.log_meal"
    assert limitation.count == 1
    assert limitation.first_seen_at is not None
    assert limitation.last_seen_at is not None

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert messages[-1].role == "assistant"
    assert "can't" in messages[-1].content


@pytest.mark.asyncio
async def test_turn_near_duplicate_limitation_increments_count(db, sample_user):
    await run_turn(
        db,
        sample_user.id,
        "log my lunch",
        ReportingLLM("log a meal from the conversation"),
    )
    await run_turn(
        db,
        sample_user.id,
        "log what I ate",
        ReportingLLM("log meal from the conversation"),
    )

    limitations = await list_limitations(db, sample_user.id)
    assert len(limitations) == 1
    assert limitations[0].count == 2
    assert limitations[0].last_seen_at >= limitations[0].first_seen_at


@pytest.mark.asyncio
async def test_turn_records_limitation_when_model_calls_unknown_capability(db, sample_user):
    await run_turn(
        db, sample_user.id, "remember my favourite colour", UnknownToolLLM("memory__save")
    )

    limitations = await list_limitations(db, sample_user.id)
    assert len(limitations) == 1
    assert limitations[0].capability_key == "memory.save"
    assert limitations[0].intent == "remember my favourite colour"


# --- Seam 2: the report capability ------------------------------------------


@pytest.mark.asyncio
async def test_report_limitation_capability_records_then_merges(db, sample_user):
    capability = build_default_registry().get("assistant.report_limitation")
    context = CapabilityContext(db=db, user_id=sample_user.id, today=date.today())

    first = await capability.run(
        context,
        ReportLimitationInput(intent="log a meal from chat", capability_key="nutrition.log_meal"),
    )
    second = await capability.run(
        context,
        ReportLimitationInput(intent="log meal from chat", capability_key="nutrition.log_meal"),
    )

    assert first.output["recorded"] is True
    assert first.output["count"] == 1
    assert second.output["count"] == 2
    rows = await list_limitations(db, sample_user.id)
    assert len(rows) == 1


# --- Service ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_same_capability_key_merges_even_when_wording_differs(db, sample_user):
    await record_limitation(db, sample_user.id, "remember my favourite colour", "memory.save")
    await record_limitation(db, sample_user.id, "track my mood hourly", "memory.save")

    rows = await list_limitations(db, sample_user.id)
    assert len(rows) == 1
    assert rows[0].count == 2


@pytest.mark.asyncio
async def test_close_limitation_marks_it_closed(db, sample_user):
    limitation = await record_limitation(db, sample_user.id, "play my podcast")

    closed = await close_limitation(db, sample_user.id, limitation.id)

    assert closed.status == "closed"
    assert closed.closed_at is not None
    assert await list_limitations(db, sample_user.id) == []


# --- Review API -------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_limitations_orders_by_frequency(client, db, sample_user):
    await record_limitation(db, sample_user.id, "play my podcast")
    await record_limitation(db, sample_user.id, "log a meal")
    await record_limitation(db, sample_user.id, "log a meal for me")

    response = await client.get("/api/limitations", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert [item["count"] for item in body] == [2, 1]
    assert body[0]["capability_key"] is None


@pytest.mark.asyncio
async def test_close_limitation_route_moves_it_out_of_open(client, db, sample_user):
    limitation = await record_limitation(db, sample_user.id, "play my podcast")

    response = await client.post(
        f"/api/limitations/{limitation.id}/close", headers=_headers(sample_user.id)
    )

    assert response.status_code == 200
    assert response.json()["status"] == "closed"
    assert (await client.get("/api/limitations", headers=_headers(sample_user.id))).json() == []
    closed = await client.get("/api/limitations?status=closed", headers=_headers(sample_user.id))
    assert len(closed.json()) == 1


@pytest.mark.asyncio
async def test_close_unknown_limitation_returns_404(client, sample_user):
    response = await client.post(
        "/api/limitations/does-not-exist/close", headers=_headers(sample_user.id)
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_limitation_routes_require_auth(client):
    assert (await client.get("/api/limitations")).status_code in (401, 403)
    assert (await client.post("/api/limitations/x/close")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_limitations_are_user_scoped(client, db):
    first = await client.post(
        "/api/auth/register", json={"email": "l1@e.com", "password": "p", "name": "L1"}
    )
    second = await client.post(
        "/api/auth/register", json={"email": "l2@e.com", "password": "p", "name": "L2"}
    )
    first_id = first.json()["user"]["id"]
    second_id = second.json()["user"]["id"]
    await record_limitation(db, first_id, "log a meal")
    await record_limitation(db, second_id, "play my podcast")

    first_body = (await client.get("/api/limitations", headers=_headers(first_id))).json()
    second_body = (await client.get("/api/limitations", headers=_headers(second_id))).json()

    assert [item["intent"] for item in first_body] == ["log a meal"]
    assert [item["intent"] for item in second_body] == ["play my podcast"]


# --- Migration --------------------------------------------------------------


def test_limitations_migration_upgrades_and_downgrades_cleanly(tmp_path):
    backend_dir = Path(__file__).parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "limitations.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    command.upgrade(config, "head")
    upgraded = inspect(create_engine(f"sqlite:///{database_path}"))
    assert "limitations" in upgraded.get_table_names()

    command.downgrade(config, "2026_09_12_message_view_references")
    downgraded = inspect(create_engine(f"sqlite:///{database_path}"))
    assert "limitations" not in downgraded.get_table_names()
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1
