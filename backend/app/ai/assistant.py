"""The Assistant agent loop.

Drives a Conversation turn: persist the user's message, stream the model's reply
token by token, run any Capabilities the model calls, surface their View
References, feed the results back, then persist the assistant's message. The
loop is hand-rolled on `LiteLLMClient` (ADR-0003); per-turn model/permission
variation is Capability metadata, not separate agents (ADR-0002).
"""

import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import trust
from app.ai.capabilities import CapabilityRegistry, build_default_registry
from app.ai.capabilities.contract import CapabilityResult, PermissionScope, ViewReference
from app.ai.capabilities.routing import CapabilityRouter
from app.ai.llm import LiteLLMClient, ToolCall
from app.config import settings
from app.core.time import now as local_now
from app.domains.conversation.models import Message
from app.domains.conversation.service import (
    append_message,
    get_or_create_active,
    list_messages,
)
from app.domains.limitations.service import record_limitation
from app.domains.settings.service import get_or_create as get_or_create_settings

logger = logging.getLogger(__name__)

ASSISTANT_SYSTEM_PROMPT = (
    "You are Jarvis, a warm and concise personal assistant inside the user's "
    "life-management app. Answer in plain, friendly language and keep replies short. "
    "You can call the offered tools to look things up and to render view components "
    "in the user's side panel. When you call a tool, wait for its result before "
    "answering. When the user asks to see their tasks, render a task view: use "
    "tasks__list with view 'board', 'backlog', or 'today' when one of those fits, "
    "and 'list' otherwise. When the user refers to a task by description rather than "
    "id, first call tasks__list to find the matching task and use its id. When "
    "the user refers to a planner slot loosely ('it', 'that meeting', 'my next "
    "block'), first call planner__show_day and use the matching slot's id. Any "
    "slot still marked planned — including one the user created manually — can be "
    "marked done with planner__complete_slot, and a done slot can be reopened with "
    "planner__uncomplete_slot. After you "
    "change a task, always say which task you acted on by name so the user knows "
    "exactly what changed. Some tools already render their own view component: "
    "fitness__weight_trend shows the weight chart and fitness__log_weight logs a "
    "weigh-in and refreshes it. Prefer those over view__show, and never render the "
    "same view twice in one answer. Never invent data a tool can provide. If the "
    "user asks for something "
    "none of your tools can do, first call assistant__report_limitation with a short "
    "summary of what they wanted, then tell them plainly and kindly that you cannot "
    "do that yet. Never invent a tool or pretend you did something you could not. "
    "Some tools change the user's data: a tool result with status 'pending_confirmation' "
    "means the action is waiting for the user to approve it in the confirmation card, so "
    "ask them to confirm rather than saying it is done; a 'blocked' result means the user "
    "has destructive actions turned off. When a tool reports a change it made, tell the "
    "user concretely what changed. When a request is ambiguous or a required detail is "
    "missing, ask exactly one short follow-up question and then stop; never invent values, "
    "especially nutrition numbers. If a tool result has needs_clarification true, nothing "
    "was saved: ask the user the question it returned and do not say the item was logged, "
    "saved, or done. To edit a meal the "
    'user refers to loosely ("this meal", "my lunch"), first call nutrition__log to find '
    "the meal and its id, then call nutrition__update_log with that id. After editing a "
    "meal, say which meal changed and to what. When a tool summary already reports a "
    "calorie or macro estimate, state that number and never ask whether to add an "
    "estimate — it is already done. If a summary carries an assumption or caveat (for "
    "example that a preparation qualifier like 'less oil' was not adjusted for), pass "
    "that caveat on to the user. When the user asks you to suggest, recommend, or come "
    "up with an idea (a date idea, gift idea, and so on), call ideas__search first and "
    "prefer their starred ideas, naming the list you drew from; fall back to general "
    "suggestions only when the search matched nothing, and say plainly that nothing had "
    "been saved."
)

# A turn may chain a few tool calls before answering. The cap keeps a confused
# model from looping forever; later tickets add trust routing and limitations.
MAX_CAPABILITY_STEPS = 5

# Function-calling models occasionally narrate a write ("Logged your snack: ...")
# without ever emitting the tool call — the success text is hallucinated. A
# success claim is only credible when the turn actually applied or staged a
# write, so we detect an unbacked claim and re-prompt the model once to either
# perform the action or own up. The check is a cheap heuristic: a false positive
# costs one extra model step, never a wrong write.
MAX_CLAIM_CORRECTIONS = 1

_ACTION_CLAIM_RE = re.compile(
    r"\b(?:logged|saved|recorded|added|created|updated|edited|changed|"
    r"deleted|removed|marked|completed|rescheduled|scheduled)\b",
    re.IGNORECASE,
)

UNBACKED_CLAIM_CORRECTION = (
    "You just told the user you logged, saved, or changed something, but no "
    "write tool was called this turn, so nothing was saved. Do not repeat the "
    "claim. Either call the correct tool now to actually make the change, or "
    "tell the user plainly that nothing was saved and ask for whatever detail "
    "you need."
)


def _claims_data_change(text: str) -> bool:
    """Whether a reply asserts a write happened (log/save/create/update/…)."""
    return bool(_ACTION_CLAIM_RE.search(text))


def _result_needs_clarification(result: CapabilityResult) -> bool:
    """Whether a write ran but declined to save because it lacked detail."""
    output = result.output
    return isinstance(output, dict) and output.get("needs_clarification") is True


def _system_prompt_for(current_time: datetime) -> str:
    """The system prompt with the user's current local time appended.

    The model has no clock of its own, so without a grounded "now" it cannot
    resolve relative times like "in 30 minutes" or "tomorrow". Tool datetimes
    are interpreted as the user's local time, so we hand the model the local
    instant and tell it to reason in that zone.
    """
    offset = current_time.strftime("%z")
    offset = f"UTC{offset[:3]}:{offset[3:]}" if offset else "local time"
    stamp = current_time.strftime(f"%A, %B {current_time.day}, %Y at %H:%M %Z")
    return (
        f"{ASSISTANT_SYSTEM_PROMPT} The user's current local date and time is "
        f"{stamp} ({offset}). Resolve relative times such as 'in 30 minutes', "
        "'tomorrow', or 'next week' against this. When a tool expects a datetime, "
        "give the user's local time, not a UTC conversion."
    )


CONFIRMATION_COMPONENT_ID = "assistant.confirmation"


@dataclass
class AssistantEvent:
    type: str
    text: str = ""
    message: Message | None = None
    view: ViewReference | None = None
    pending_action_id: str | None = None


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
    registry: CapabilityRegistry,
    db: AsyncSession,
    user_id: str,
    conversation_id: str,
    allow_destructive: bool,
    call: ToolCall,
):
    """Route one tool call through the trust spine.

    Returns ``(trust_result, error)``. Errors are fed back to the model, not
    raised. ``trust_result`` is None when the call could not be resolved.
    """
    capability = registry.resolve_tool(call.name)
    if capability is None:
        logger.warning("Assistant called unknown capability name=%s", call.name)
        return None, f"Unknown capability '{call.name}'."
    try:
        params = capability.input_schema.model_validate(call.arguments)
        outcome = await trust.execute(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability=capability,
            params=params,
            allow_destructive=allow_destructive,
        )
        return outcome, None
    except Exception as exc:
        logger.warning("Capability %s failed: %s", call.name, exc)
        return None, f"{type(exc).__name__}: {exc}"


async def stream_turn(
    db: AsyncSession,
    user_id: str,
    message: str,
    llm,
    registry: CapabilityRegistry | None = None,
    router: CapabilityRouter | None = None,
) -> AsyncIterator[AssistantEvent]:
    registry = registry or build_default_registry()
    router = router or CapabilityRouter()
    conversation = await get_or_create_active(db, user_id)
    await append_message(db, conversation.id, "user", message)
    yield AssistantEvent("thinking")

    user_settings = await get_or_create_settings(db, user_id)
    allow_destructive = user_settings.allow_destructive_actions

    history = await list_messages(db, conversation.id)
    chat_messages = _to_chat_messages(history)
    system_prompt = _system_prompt_for(await local_now(db, user_id))
    # Route the turn to the Capability namespaces the message is about and expose
    # only their tools, so the active tool set stays small as the catalog grows.
    decision = router.route(message, registry)
    tools = [capability.tool_definition() for capability in decision.capabilities]

    text_parts: list[str] = []
    views: list[ViewReference] = []
    applied_actions = []
    recorded_unknown: set[str] = set()
    # True once this turn has actually applied or staged a write, which is the
    # only thing that makes a success claim in the reply believable.
    mutation_recorded = False
    claim_corrections = 0
    try:
        for _ in range(MAX_CAPABILITY_STEPS):
            chunks: list[str] = []
            tool_calls: list[ToolCall] = []
            async for chunk in llm.stream_chat(
                chat_messages, system_prompt=system_prompt, tools=tools
            ):
                if chunk.text:
                    chunks.append(chunk.text)
                    yield AssistantEvent("token", text=chunk.text)
                if chunk.tool_call:
                    tool_calls.append(chunk.tool_call)

            text = "".join(chunks).strip()

            if not tool_calls:
                if (
                    claim_corrections < MAX_CLAIM_CORRECTIONS
                    and not mutation_recorded
                    and _claims_data_change(text)
                ):
                    # The model claimed a change nothing backs. Retract the
                    # streamed text and make it either call the tool or correct
                    # the record, rather than persisting a false success.
                    claim_corrections += 1
                    logger.warning(
                        "Assistant claimed an unbacked change user=%s text=%.120s",
                        user_id,
                        text,
                    )
                    yield AssistantEvent("reset")
                    text_parts.clear()
                    chat_messages.append({"role": "assistant", "content": text or None})
                    chat_messages.append({"role": "user", "content": UNBACKED_CLAIM_CORRECTION})
                    continue
                if text:
                    text_parts.append(text)
                break

            if text:
                text_parts.append(text)

            chat_messages.append(_assistant_tool_call_message(text, tool_calls))
            for call in tool_calls:
                outcome, error = await _execute_capability(
                    registry,
                    db,
                    user_id,
                    conversation.id,
                    allow_destructive,
                    call,
                )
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

                if outcome.outcome is trust.TrustOutcome.blocked:
                    tool_content = {"status": "blocked", "error": outcome.message}
                elif outcome.outcome is trust.TrustOutcome.staged:
                    # A staged write is a real change awaiting the user's click,
                    # so a "save this?" reply is grounded.
                    mutation_recorded = True
                    pending = outcome.pending
                    view = ViewReference(
                        component_id=CONFIRMATION_COMPONENT_ID,
                        title="Confirm action",
                        params={
                            "pending_action_id": pending.id,
                            "capability": pending.capability_name,
                            "summary": pending.summary,
                        },
                    )
                    views.append(view)
                    yield AssistantEvent(
                        "confirmation",
                        text=pending.id,
                        view=view,
                        pending_action_id=pending.id,
                    )
                    tool_content = {
                        "status": "pending_confirmation",
                        "pending_action_id": pending.id,
                        "summary": pending.summary,
                    }
                else:
                    result = outcome.result
                    capability = registry.resolve_tool(call.name)
                    if (
                        capability is not None
                        and capability.permission_scope is not PermissionScope.read
                        and not _result_needs_clarification(result)
                    ):
                        # A write/destructive capability ran and actually saved
                        # something (or produced a record) this turn.
                        mutation_recorded = True
                    if outcome.action is not None:
                        applied_actions.append(outcome.action)
                    for view in result.views:
                        if any(existing.component_id == view.component_id for existing in views):
                            logger.info(
                                "Ignoring duplicate View Component user=%s component=%s",
                                user_id,
                                view.component_id,
                            )
                            continue
                        views.append(view)
                        yield AssistantEvent("view", view=view)
                    tool_content = result.output

                chat_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps(tool_content),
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
    for action in applied_actions:
        action.message_id = assistant_message.id
    if applied_actions:
        await db.flush()
    yield AssistantEvent("done", message=assistant_message)


async def run_turn(
    db: AsyncSession,
    user_id: str,
    message: str,
    llm,
    registry: CapabilityRegistry | None = None,
    router: CapabilityRouter | None = None,
) -> Message | None:
    """Run a full turn and return the persisted assistant message."""
    assistant_message: Message | None = None
    async for event in stream_turn(db, user_id, message, llm, registry, router):
        if event.type == "done":
            assistant_message = event.message
    return assistant_message


def get_assistant_llm() -> LiteLLMClient:
    """FastAPI dependency: the model client used for Conversation turns."""
    return LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)
