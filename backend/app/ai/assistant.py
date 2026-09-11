"""The Assistant agent loop.

Drives a Conversation turn: persist the user's message, stream the model's reply
token by token, run any Capabilities the model calls, surface their View
References, feed the results back, then persist the assistant's message. The
loop is hand-rolled on `LiteLLMClient` (ADR-0003); per-turn model/permission
variation is Capability metadata, not separate agents (ADR-0002).
"""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.capabilities import CapabilityRegistry, build_default_registry
from app.ai.capabilities.contract import CapabilityContext, ViewReference
from app.ai.llm import LiteLLMClient, ToolCall
from app.config import settings
from app.domains.conversation.models import Message
from app.domains.conversation.service import (
    append_message,
    get_or_create_active,
    list_messages,
)
from app.domains.limitations.service import record_limitation

logger = logging.getLogger(__name__)

ASSISTANT_SYSTEM_PROMPT = (
    "You are Jarvis, a warm and concise personal assistant inside the user's "
    "life-management app. Answer in plain, friendly language and keep replies short. "
    "You can call the offered tools to look things up and to render view components "
    "in the user's side panel. When you call a tool, wait for its result before "
    "answering. Never invent data a tool can provide. If the user asks for something "
    "none of your tools can do, first call assistant__report_limitation with a short "
    "summary of what they wanted, then tell them plainly and kindly that you cannot "
    "do that yet. Never invent a tool or pretend you did something you could not."
)

# A turn may chain a few tool calls before answering. The cap keeps a confused
# model from looping forever; later tickets add trust routing and limitations.
MAX_CAPABILITY_STEPS = 5


@dataclass
class AssistantEvent:
    type: str
    text: str = ""
    message: Message | None = None
    view: ViewReference | None = None


def _to_chat_messages(messages: list[Message]) -> list[dict]:
    return [{"role": m.role, "content": m.content} for m in messages]


def _assistant_tool_call_message(text: str, tool_calls: list[ToolCall]) -> dict:
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in tool_calls
        ],
    }


async def _execute_capability(
    registry: CapabilityRegistry, context: CapabilityContext, call: ToolCall
):
    """Run one tool call, returning (result, error). Errors are fed back, not raised."""
    capability = registry.resolve_tool(call.name)
    if capability is None:
        logger.warning("Assistant called unknown capability name=%s", call.name)
        return None, f"Unknown capability '{call.name}'."
    try:
        params = capability.input_schema.model_validate(call.arguments)
        return await capability.run(context, params), None
    except Exception as exc:
        logger.warning("Capability %s failed: %s", call.name, exc)
        return None, f"{type(exc).__name__}: {exc}"


async def stream_turn(
    db: AsyncSession,
    user_id: str,
    message: str,
    llm,
    registry: CapabilityRegistry | None = None,
) -> AsyncIterator[AssistantEvent]:
    registry = registry or build_default_registry()
    conversation = await get_or_create_active(db, user_id)
    await append_message(db, conversation.id, "user", message)
    yield AssistantEvent("thinking")

    history = await list_messages(db, conversation.id)
    chat_messages = _to_chat_messages(history)
    tools = registry.tool_definitions()
    context = CapabilityContext(db=db, user_id=user_id)

    text_parts: list[str] = []
    views: list[ViewReference] = []
    recorded_unknown: set[str] = set()
    try:
        for _ in range(MAX_CAPABILITY_STEPS):
            chunks: list[str] = []
            tool_calls: list[ToolCall] = []
            async for chunk in llm.stream_chat(
                chat_messages, system_prompt=ASSISTANT_SYSTEM_PROMPT, tools=tools
            ):
                if chunk.text:
                    chunks.append(chunk.text)
                    yield AssistantEvent("token", text=chunk.text)
                if chunk.tool_call:
                    tool_calls.append(chunk.tool_call)

            text = "".join(chunks).strip()
            if text:
                text_parts.append(text)

            if not tool_calls:
                break

            chat_messages.append(_assistant_tool_call_message(text, tool_calls))
            for call in tool_calls:
                result, error = await _execute_capability(registry, context, call)
                if error is not None:
                    if (
                        registry.resolve_tool(call.name) is None
                        and call.name not in recorded_unknown
                    ):
                        # The model reached for a Capability that does not exist:
                        # a strong signal of an unmet intent. Capture it once per
                        # turn so the user's request is visible for review.
                        recorded_unknown.add(call.name)
                        await record_limitation(
                            db,
                            user_id,
                            message,
                            call.name.replace("__", "."),
                        )
                    chat_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "name": call.name,
                            "content": json.dumps({"error": error}),
                        }
                    )
                    continue
                for view in result.views:
                    views.append(view)
                    yield AssistantEvent("view", view=view)
                chat_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps(result.output),
                    }
                )
        else:
            logger.warning("Assistant hit the capability step cap user=%s", user_id)
    except Exception:
        logger.exception("Assistant turn failed user=%s", user_id)
        yield AssistantEvent("error", text="Sorry, something went wrong. Please try again.")
        return

    reply = "\n\n".join(text_parts).strip()
    assistant_message = await append_message(
        db,
        conversation.id,
        "assistant",
        reply,
        view_references=[view.to_dict() for view in views],
    )
    yield AssistantEvent("done", message=assistant_message)


async def run_turn(
    db: AsyncSession,
    user_id: str,
    message: str,
    llm,
    registry: CapabilityRegistry | None = None,
) -> Message | None:
    """Run a full turn and return the persisted assistant message."""
    assistant_message: Message | None = None
    async for event in stream_turn(db, user_id, message, llm, registry):
        if event.type == "done":
            assistant_message = event.message
    return assistant_message


def get_assistant_llm() -> LiteLLMClient:
    """FastAPI dependency: the model client used for Conversation turns."""
    return LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)
