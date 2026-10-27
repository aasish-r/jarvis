import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar, runtime_checkable

import litellm
from litellm import acompletion
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


@dataclass
class ToolCall:
    """A model's request to run one Capability."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatChunk:
    """One streamed piece of a chat completion: text, or a completed tool call."""

    text: str = ""
    tool_call: ToolCall | None = None


_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(.*?)\n?\s*```", re.DOTALL)

DEFAULT_TIMEOUT_SECONDS = 30.0
# Deepseek's public API occasionally hits a 30s read timeout on small prompts.
# A single retry covers that without making the user wait for a third 30s
# attempt. Backoff is short — these are not rate-limit errors.
RETRYABLE_LLM_EXCEPTIONS: tuple[type[BaseException], ...] = (
    litellm.Timeout,
    litellm.APIConnectionError,
    litellm.InternalServerError,
    litellm.ServiceUnavailableError,
)
MAX_LLM_ATTEMPTS = 2
RETRY_BACKOFF_SECONDS = 1.0


def _strip_json_fences(text: str) -> str:
    m = _FENCE_RE.search(text)
    return m.group(1).strip() if m else text.strip()


async def _acompletion_with_retry(**kwargs):
    last_exc: BaseException | None = None
    for attempt in range(1, MAX_LLM_ATTEMPTS + 1):
        try:
            return await acompletion(**kwargs)
        except RETRYABLE_LLM_EXCEPTIONS as exc:
            last_exc = exc
            if attempt >= MAX_LLM_ATTEMPTS:
                break
            logger.warning(
                "LLM call transient failure model=%s attempt=%d/%d error=%s — retrying",
                kwargs.get("model"),
                attempt,
                MAX_LLM_ATTEMPTS,
                type(exc).__name__,
            )
            await asyncio.sleep(RETRY_BACKOFF_SECONDS)
    assert last_exc is not None
    raise last_exc


@runtime_checkable
class LLMClient(Protocol):
    """The seam through which the model is reached.

    Callers depend on this interface, not on LiteLLM. A test can satisfy it with
    a fake; production satisfies it with `LiteLLMClient`.
    """

    async def complete(
        self,
        prompt: str,
        response_model: type[T] | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
    ) -> str | T: ...

    async def complete_tool_call(
        self,
        prompt: str,
        tools: list[dict],
        system_prompt: str | None = None,
    ) -> ToolCall | None:
        """Ask for exactly one tool call, non-streaming (ADR-0047).

        The one-shot parse harness fills a Capability's arguments without running
        it: this seam returns the model's *requested* call and never executes
        anything. No call → ``None``; malformed arguments → ``None``.
        """

    def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]: ...

    def stream_chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
        tools: list[dict] | None = None,
    ) -> AsyncIterator[ChatChunk]: ...


class LiteLLMClient:
    def __init__(self, model: str, api_key: str = ""):
        self.model = model
        self.api_key = api_key

    async def complete(
        self,
        prompt: str,
        response_model: type[T] | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
    ) -> str | T:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        logger.info("LLM call model=%s prompt_len=%d", self.model, len(prompt))
        kwargs = {
            "model": self.model,
            "messages": messages,
            "api_key": self.api_key if self.api_key else None,
            "timeout": DEFAULT_TIMEOUT_SECONDS,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        response = await _acompletion_with_retry(**kwargs)
        content = response.choices[0].message.content
        logger.debug("LLM response len=%d", len(content))

        if response_model is not None:
            try:
                parsed = json.loads(_strip_json_fences(content))
                return response_model.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError) as exc:
                logger.error(
                    "LLM response parse failed model=%s error=%s content=%.200s",
                    self.model,
                    exc,
                    content,
                )
                repair_messages = [
                    *messages,
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was not valid for the requested JSON "
                            "structure. "
                            "Return only corrected JSON for the original request.\n\n"
                            f"Original request:\n{prompt}\n\n"
                            f"Validation error:\n{exc}\n\n"
                            f"Previous response:\n{content}"
                        ),
                    },
                ]
                repair_response = await _acompletion_with_retry(
                    **{**kwargs, "messages": repair_messages}
                )
                repaired_content = repair_response.choices[0].message.content
                parsed = json.loads(_strip_json_fences(repaired_content))
                return response_model.model_validate(parsed)

        return content

    async def complete_tool_call(
        self,
        prompt: str,
        tools: list[dict],
        system_prompt: str | None = None,
    ) -> ToolCall | None:
        """One non-streaming completion that may request one tool call.

        ``tool_choice`` stays ``auto``: forced tool choice is unavailable on the
        thinking model, so the harness must treat "no call" as a normal outcome
        and fall back to structured output (ADR-0047). The call is returned, never
        executed: no Capability runs and no arguments are validated here.
        """
        messages: list[dict] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        logger.info(
            "LLM tool call model=%s prompt_len=%d tools=%d",
            self.model,
            len(prompt),
            len(tools),
        )
        response = await _acompletion_with_retry(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            tools=tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        if not tool_calls:
            logger.info("LLM returned no tool call model=%s", self.model)
            return None
        call = tool_calls[0]
        function = getattr(call, "function", None)
        name = getattr(function, "name", "") or ""
        raw_arguments = getattr(function, "arguments", "") or "{}"
        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError:
            logger.warning(
                "LLM tool call arguments were not JSON name=%s raw=%.200s",
                name,
                raw_arguments,
            )
            return None
        if not isinstance(arguments, dict):
            logger.warning(
                "LLM tool call arguments were not an object name=%s raw=%.200s",
                name,
                raw_arguments,
            )
            return None
        return ToolCall(id=getattr(call, "id", "") or "", name=name, arguments=arguments)

    async def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        messages = [{"role": "user", "content": prompt}]
        async for chunk in self.stream_chat(messages, system_prompt=system_prompt):
            if chunk.text:
                yield chunk.text

    async def stream_chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
        tools: list[dict] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Stream a chat completion, yielding text deltas and any tool calls.

        Text deltas are yielded as they arrive. Tool-call fragments are
        accumulated per index and yielded once complete, after the stream ends.
        """
        full_messages: list[dict] = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        logger.info(
            "LLM stream model=%s messages=%d tools=%d",
            self.model,
            len(full_messages),
            len(tools or []),
        )
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": full_messages,
            "api_key": self.api_key if self.api_key else None,
            "stream": True,
            "timeout": DEFAULT_TIMEOUT_SECONDS,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        response = await acompletion(**kwargs)

        pending: dict[int, dict[str, str]] = {}
        async for chunk in response:
            delta = chunk.choices[0].delta
            text = getattr(delta, "content", None)
            if text:
                yield ChatChunk(text=text)
            for fragment in getattr(delta, "tool_calls", None) or []:
                index = fragment.index if fragment.index is not None else 0
                slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
                if fragment.id:
                    slot["id"] = fragment.id
                if fragment.function is not None:
                    if fragment.function.name:
                        slot["name"] = fragment.function.name
                    if fragment.function.arguments:
                        slot["arguments"] += fragment.function.arguments

        for index in sorted(pending):
            slot = pending[index]
            raw_arguments = slot["arguments"]
            try:
                arguments = json.loads(raw_arguments) if raw_arguments else {}
            except json.JSONDecodeError:
                logger.warning(
                    "LLM tool call arguments were not JSON name=%s raw=%.200s",
                    slot["name"],
                    raw_arguments,
                )
                arguments = {}
            yield ChatChunk(
                tool_call=ToolCall(id=slot["id"], name=slot["name"], arguments=arguments)
            )


def get_llm_client(model: str | None = None) -> LLMClient:
    """Build the production client from app settings.

    `model` overrides the settings default for callers that need a named
    variant (extraction, planning, simple); api key always comes from settings.
    """
    return LiteLLMClient(
        model=model or settings.llm_model,
        api_key=settings.llm_api_key,
    )
