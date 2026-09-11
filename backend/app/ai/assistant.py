"""The Assistant agent loop.

Drives a Conversation turn: persist the user's message, stream the model's reply
token by token, then persist the assistant's message. Capabilities (tools) are
added in a later ticket; for now the Assistant answers in prose.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LiteLLMClient
from app.config import settings
from app.domains.conversation.models import Message
from app.domains.conversation.service import (
    append_message,
    get_or_create_active,
    list_messages,
)

logger = logging.getLogger(__name__)

ASSISTANT_SYSTEM_PROMPT = (
    "You are Jarvis, a warm and concise personal assistant inside the user's "
    "life-management app. Answer in plain, friendly language and keep replies short."
)


@dataclass
class AssistantEvent:
    type: str
    text: str = ""
    message: Message | None = None


def _to_chat_messages(messages: list[Message]) -> list[dict]:
    return [{"role": m.role, "content": m.content} for m in messages]


async def stream_turn(
    db: AsyncSession, user_id: str, message: str, llm
) -> AsyncIterator[AssistantEvent]:
    conversation = await get_or_create_active(db, user_id)
    await append_message(db, conversation.id, "user", message)
    yield AssistantEvent("thinking")

    history = await list_messages(db, conversation.id)
    chunks: list[str] = []
    try:
        async for delta in llm.stream_chat(
            _to_chat_messages(history), system_prompt=ASSISTANT_SYSTEM_PROMPT
        ):
            chunks.append(delta)
            yield AssistantEvent("token", text=delta)
    except Exception:
        logger.exception("Assistant turn failed user=%s", user_id)
        yield AssistantEvent("error", text="Sorry, something went wrong. Please try again.")
        return

    reply = "".join(chunks).strip()
    assistant_message = await append_message(db, conversation.id, "assistant", reply)
    yield AssistantEvent("done", message=assistant_message)


async def run_turn(db: AsyncSession, user_id: str, message: str, llm) -> Message | None:
    """Run a full turn and return the persisted assistant message."""
    assistant_message: Message | None = None
    async for event in stream_turn(db, user_id, message, llm):
        if event.type == "done":
            assistant_message = event.message
    return assistant_message


def get_assistant_llm() -> LiteLLMClient:
    """FastAPI dependency: the model client used for Conversation turns."""
    return LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)
