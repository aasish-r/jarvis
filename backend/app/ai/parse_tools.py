"""One-shot tool-shaped parse harness (ADR-0047).

Two form prefills — quick-add task parse and the filter bar parse — produce a
Capability's input shape. This module asks the model for one tool call whose
arguments are that shape, using the Capability's own tool name/description and a
draft schema derived from its input model, then validates the arguments. It is a
*parse*: nothing is executed, so there is no trust/approval step, no
`PendingAction`, no Effect and no Conversation message, and this module never
imports those seams.

Failure is two-tiered and bounded:

1. no tool call / unparseable arguments → the structured-output fallback;
2. invalid arguments → exactly one repair call re-sending the previous arguments
   and the validation error, then the structured fallback if they fail again.

The fallback is the pre-0047 `complete(..., response_model=...)` path, so a weak
parse still yields a draft the surface can edit instead of blocking the form.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from app.ai.capabilities.contract import Capability
from app.ai.llm import LLMClient

logger = logging.getLogger(__name__)

#: The one instruction every tool-shaped parse starts with. Capability-specific
#: inference guidance is appended by the owning parser.
PARSE_INSTRUCTION = (
    "You are filling in one tool call's arguments for a request. Call the tool "
    "exactly once with the arguments the sentence/context imply. Nothing is "
    "executed: no task is created and no read runs. Fill only fields the sentence "
    "states or clearly implies."
)

#: Appended once for the structured fallback: the same draft model, no tool.
FALLBACK_INSTRUCTION = (
    "Return only a JSON object matching the tool arguments schema; do not call a tool."
)


@dataclass(frozen=True)
class ToolShape[T: BaseModel]:
    """One Capability's tool definition plus the draft model its arguments fill."""

    tool: dict[str, Any]
    model: type[T]
    instruction: str


def build_tool_shape[T: BaseModel](
    capability: Capability,
    model: type[T],
    *,
    instruction: str = PARSE_INSTRUCTION,
    omit: frozenset[str] = frozenset(),
) -> ToolShape[T]:
    """Keep the Capability's name/description; swap in the parse draft parameters.

    ``model`` is usually the Capability input itself (plus parse-only fields), so
    a shared field is defined once and its tool schema is generated, not retyped.
    ``omit`` drops arguments a parse can never mean (e.g. the create tool's
    ``confirm_similar``, which describes an action, not a sentence).
    """
    tool = capability.tool_definition(parameters=model)
    if omit:
        parameters = tool["function"]["parameters"]
        properties = parameters.get("properties", {})
        for name in omit:
            properties.pop(name, None)
        if "required" in parameters:
            parameters["required"] = [name for name in parameters["required"] if name not in omit]
    return ToolShape(tool=tool, model=model, instruction=instruction)


def _expected_tool_name(shape: ToolShape[Any]) -> str:
    return shape.tool["function"]["name"]


def render_context(
    *,
    text: str,
    goals: list[dict[str, Any]] | None = None,
    today: str | date | None = None,
) -> str:
    """The one user message both parses send: the sentence, goals, today's date."""
    goals_block = json.dumps(goals, indent=2) if goals else "No active goals."
    today_str = today.isoformat() if isinstance(today, date) else today or "not specified"
    return f"Today's date: {today_str}\nUser's active goals:\n{goals_block}\n\nRequest: {text}"


def _repair_context(context: str, call_arguments: dict[str, Any], error: ValidationError) -> str:
    """The one repair message: the original context plus what was wrong."""
    return (
        f"{context}\n\n"
        "Your previous tool arguments were invalid:\n"
        f"{json.dumps(call_arguments, indent=2, default=str)}\n\n"
        f"Validation error:\n{error}\n\n"
        "Call the tool exactly once more to correct the tool arguments."
    )


def _fallback_instruction(shape: ToolShape[Any]) -> str:
    """The JSON-mode system prompt: the same guidance, no tool-call framing.

    ``shape.instruction`` deliberately says "Call the tool exactly once"; repeating
    that in the fallback would contradict "do not call a tool". Only the tool's
    inference guidance is carried across.
    """
    if shape.instruction.startswith(PARSE_INSTRUCTION):
        guidance = shape.instruction[len(PARSE_INSTRUCTION) :].strip()
    elif shape.instruction.strip() == FALLBACK_INSTRUCTION:
        guidance = ""
    else:
        guidance = shape.instruction.strip()
    return FALLBACK_INSTRUCTION if not guidance else f"{FALLBACK_INSTRUCTION}\n\n{guidance}"


async def _structured_fallback[T: BaseModel](
    llm: LLMClient, shape: ToolShape[T], context: str
) -> T:
    """The pre-tool path: ask for the same draft model as plain JSON."""
    logger.info("Tool-shaped parse fell back to structured output")
    result = await llm.complete(
        context,
        response_model=shape.model,
        system_prompt=_fallback_instruction(shape),
    )
    return cast(T, result)


async def parse_with_tool[T: BaseModel](llm: LLMClient, shape: ToolShape[T], context: str) -> T:
    """Fill ``shape.model`` from one tool call, with one repair and one fallback.

    A call must name the shape's own tool: a hallucinated tool name means the
    arguments are not this Capability's, so it falls back instead of validating
    them into the draft.
    """
    expected = _expected_tool_name(shape)
    call = await llm.complete_tool_call(context, [shape.tool], system_prompt=shape.instruction)
    if call is not None and call.name != expected:
        logger.warning(
            "Tool-shaped parse got tool=%r, expected %r — falling back", call.name, expected
        )
        call = None
    if call is not None:
        try:
            return shape.model.model_validate(call.arguments)
        except ValidationError as error:
            logger.info(
                "Tool-shaped parse arguments invalid tool=%s error=%s — repairing once",
                call.name,
                error,
            )
            repaired = await llm.complete_tool_call(
                _repair_context(context, call.arguments, error),
                [shape.tool],
                system_prompt=shape.instruction,
            )
            if repaired is not None and repaired.name != expected:
                logger.warning(
                    "Tool-shaped parse repair got tool=%r, expected %r — falling back",
                    repaired.name,
                    expected,
                )
                repaired = None
            if repaired is not None:
                try:
                    return shape.model.model_validate(repaired.arguments)
                except ValidationError as second_error:
                    logger.warning(
                        "Tool-shaped parse arguments still invalid tool=%s error=%s",
                        repaired.name,
                        second_error,
                    )
            else:
                logger.warning("Tool-shaped parse repair returned no usable tool call")

    return await _structured_fallback(llm, shape, context)
