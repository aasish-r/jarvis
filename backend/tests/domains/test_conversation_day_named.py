from datetime import timedelta

import pytest

from app.ai.assistant import get_assistant_llm
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.core.time import today as local_today


class LogMealLLM:
    """Scripted model: logs a meal (with the given arguments), then answers."""

    def __init__(self, arguments: dict):
        self.arguments = arguments
        self.steps = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.steps += 1
        if self.steps == 1:
            yield ChatChunk(
                tool_call=ToolCall(
                    id="call_1", name="nutrition__log_meal", arguments=self.arguments
                )
            )
        else:
            yield ChatChunk(text="Logged.")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _log_through_a_turn(client, user_id: str, arguments: dict) -> dict:
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: LogMealLLM(arguments)
    turn = await client.post(
        "/api/conversation/turn", headers=_headers(user_id), json={"message": "had oats"}
    )
    assert turn.status_code == 200
    conversation = await client.get("/api/conversation", headers=_headers(user_id))
    actions = [a for m in conversation.json()["messages"] for a in m["actions"]]
    assert len(actions) == 1
    return actions[0]


@pytest.mark.asyncio
async def test_a_meal_logged_with_no_day_is_receipted_for_today(client, db, sample_user):
    today = await local_today(db, sample_user.id)

    action = await _log_through_a_turn(
        client, sample_user.id, {"description": "oats", "meal_type": "breakfast", "total_kcal": 300}
    )

    assert f"for today, {today:%a %b} {today.day}" in action["label"]
    assert action["undoable"] is True


@pytest.mark.asyncio
async def test_a_meal_logged_for_yesterday_is_receipted_for_yesterday(client, db, sample_user):
    yesterday = await local_today(db, sample_user.id) - timedelta(days=1)

    action = await _log_through_a_turn(
        client,
        sample_user.id,
        {
            "description": "oats",
            "meal_type": "breakfast",
            "total_kcal": 300,
            "date": yesterday.isoformat(),
        },
    )

    assert f"for yesterday, {yesterday:%a %b} {yesterday.day}" in action["label"]
    assert action["undoable"] is True


@pytest.mark.asyncio
async def test_a_write_with_no_day_parameter_gets_no_day_on_its_receipt(client, db, sample_user):
    from app.main import app

    class WeightLLM(LogMealLLM):
        async def stream_chat(self, messages, system_prompt=None, tools=None):
            self.steps += 1
            if self.steps == 1:
                yield ChatChunk(
                    tool_call=ToolCall(id="c", name="goals__create", arguments={"name": "Run"})
                )
            else:
                yield ChatChunk(text="Done.")

    app.dependency_overrides[get_assistant_llm] = lambda: WeightLLM({})
    await client.post(
        "/api/conversation/turn", headers=_headers(sample_user.id), json={"message": "goal"}
    )
    conversation = await client.get("/api/conversation", headers=_headers(sample_user.id))

    labels = [a["label"] for m in conversation.json()["messages"] for a in m["actions"]]
    assert all("for today" not in label for label in labels)
