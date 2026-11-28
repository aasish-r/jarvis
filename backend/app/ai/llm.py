import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar, runtime_checkable

import litellm
from litellm import acompletion
from pydantic import BaseModel, ValidationError

from app.ai import telemetry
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


def _provider_for(model: str) -> str | None:
    """The provider LiteLLM resolves for this model string, or None if unknown."""
    try:
        _model, provider, _key, _base = litellm.get_llm_provider(model)
    except Exception:
        return None
    return provider


def _elapsed_ms(started: float) -> int:
    """Whole milliseconds since a ``time.monotonic()`` reading (never negative)."""
    return max(0, round((time.monotonic() - started) * 1000))


def _add_usage(totals: tuple[int | None, int | None], usage) -> tuple[int | None, int | None]:
    """Accumulate LiteLLM's reported usage across the calls inside one method.

    A missing usage window leaves the column NULL rather than guessing; a
    present one adds to whatever an earlier attempt in the same method reported.
    """
    input_tokens, output_tokens = telemetry.model_usage_tokens(usage)
    total_in, total_out = totals
    if input_tokens is not None:
        total_in = (total_in or 0) + input_tokens
    if output_tokens is not None:
        total_out = (total_out or 0) + output_tokens
    return total_in, total_out


# Thinking-on responses with a large output cap can legitimately run past 30s.
DEFAULT_TIMEOUT_SECONDS = 60.0
# Hosted LLM APIs occasionally hit a read timeout or a transient 5xx. A single
# retry covers that without making the user wait for a third full attempt.
# Backoff is short — these are not rate-limit errors.
RETRYABLE_LLM_EXCEPTIONS: tuple[type[BaseException], ...] = (
    litellm.Timeout,
    litellm.APIConnectionError,
    litellm.InternalServerError,
    litellm.ServiceUnavailableError,
)
MAX_LLM_ATTEMPTS = 2
RETRY_BACKOFF_SECONDS = 1.0

# Anthropic needs an explicit output cap (litellm would otherwise send 4096, and
# adaptive-thinking tokens count against it), and rejects any non-default
# ``temperature`` on the models we run.
ANTHROPIC_MAX_TOKENS = 16000


def describe_parse_error(exc: Exception) -> str:
    """An error's type and, for validation errors, its field paths — never values.

    Model output can echo whatever it read (an email, a journal entry), and a
    pydantic message embeds ``input_value``; logs carry neither.
    """
    if isinstance(exc, ValidationError):
        paths = sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
        return f"ValidationError fields={','.join(paths)[:300]}"
    return type(exc).__name__


def _schema_instruction(response_model: type[BaseModel]) -> str:
    """System-prompt text that pins the reply to ``response_model``'s JSON schema."""
    schema = json.dumps(response_model.model_json_schema(), separators=(",", ":"))
    return (
        "Respond with a single JSON object that validates against this JSON schema, "
        "using exactly these field names and no others, and nothing outside the JSON:\n"
        f"{schema}"
    )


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
        self.provider = _provider_for(model)

    def _provider_params(self, temperature: float | None = None) -> dict[str, Any]:
        """Request params that depend on the provider, in one place.

        Anthropic: no ``temperature`` (non-default values are a 400) and an
        explicit ``max_tokens``. Everything else: ``temperature`` when given.
        """
        if self.provider == "anthropic":
            return {"max_tokens": ANTHROPIC_MAX_TOKENS}
        if temperature is not None:
            return {"temperature": temperature}
        return {}

    async def _record_call(
        self,
        *,
        started: float,
        tokens: tuple[int | None, int | None],
        status: str,
        error_class: str | None = None,
        scope: telemetry.LLMCallScope | None = None,
    ) -> None:
        """Write this call's telemetry row (no-op outside an ``llm_call_scope``)."""
        await telemetry.record_llm_call(
            model=self.model,
            provider=self.provider,
            latency_ms=_elapsed_ms(started),
            status=status,
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            error_class=error_class,
            scope=scope,
        )

    async def complete(
        self,
        prompt: str,
        response_model: type[T] | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
    ) -> str | T:
        messages = []
        system_content = system_prompt
        if response_model is not None:
            # The reply is parsed against this model, so the model is told the
            # exact shape; a prompt that only says "matching the schema" leaves
            # field names to a guess (Haiku guessed wrong, forcing a repair call).
            schema_note = _schema_instruction(response_model)
            system_content = f"{system_prompt}\n\n{schema_note}" if system_prompt else schema_note
        if system_content:
            messages.append({"role": "system", "content": system_content})
        messages.append({"role": "user", "content": prompt})

        logger.info("LLM call model=%s prompt_len=%d", self.model, len(prompt))
        kwargs = {
            "model": self.model,
            "messages": messages,
            "api_key": self.api_key if self.api_key else None,
            "timeout": DEFAULT_TIMEOUT_SECONDS,
            **self._provider_params(temperature),
        }
        scope = telemetry.current_scope()
        started = time.monotonic()
        tokens: tuple[int | None, int | None] = (None, None)
        status = telemetry.STATUS_OK
        error_class: str | None = None
        try:
            response = await _acompletion_with_retry(**kwargs)
            tokens = _add_usage(tokens, getattr(response, "usage", None))
            content = response.choices[0].message.content
            logger.debug("LLM response len=%d", len(content))

            if response_model is not None:
                try:
                    parsed = json.loads(_strip_json_fences(content))
                    return response_model.model_validate(parsed)
                except (json.JSONDecodeError, ValidationError) as exc:
                    logger.error(
                        "LLM response parse failed model=%s error=%s content_len=%d",
                        self.model,
                        describe_parse_error(exc),
                        len(content or ""),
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
                    tokens = _add_usage(tokens, getattr(repair_response, "usage", None))
                    repaired_content = repair_response.choices[0].message.content
                    parsed = json.loads(_strip_json_fences(repaired_content))
                    return response_model.model_validate(parsed)

            return content
        except Exception as exc:
            status = telemetry.STATUS_ERROR
            error_class = type(exc).__name__
            raise
        finally:
            await self._record_call(
                started=started,
                tokens=tokens,
                status=status,
                error_class=error_class,
                scope=scope,
            )

    async def complete_with_web_search(self, prompt: str, system_prompt: str | None = None) -> str:
        """One completion that may search the web first; the model's final text.

        Anthropic models get the server-side ``web_search`` tool; other providers
        get LiteLLM's ``web_search_options``. Raises on failure like ``complete``.
        """
        return await _complete_with_web_search(self, prompt, system_prompt)

    async def complete_tool_call(
        self,
        prompt: str,
        tools: list[dict],
        system_prompt: str | None = None,
    ) -> ToolCall | None:
        """One non-streaming completion that may request one tool call.

        ``tool_choice`` stays ``auto``: auto lets the model think before calling,
        forced choice skips thinking on Claude and is unsupported on some models,
        so the harness must treat "no call" as a normal outcome and fall back to
        structured output (ADR-0047). The call is returned, never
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
        scope = telemetry.current_scope()
        started = time.monotonic()
        tokens: tuple[int | None, int | None] = (None, None)
        status = telemetry.STATUS_OK
        error_class: str | None = None
        try:
            response = await _acompletion_with_retry(
                model=self.model,
                messages=messages,
                api_key=self.api_key if self.api_key else None,
                timeout=DEFAULT_TIMEOUT_SECONDS,
                tools=tools,
                tool_choice="auto",
                **self._provider_params(),
            )
            tokens = _add_usage(tokens, getattr(response, "usage", None))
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
                    "LLM tool call arguments were not JSON name=%s raw_len=%d",
                    name,
                    len(raw_arguments),
                )
                return None
            if not isinstance(arguments, dict):
                logger.warning(
                    "LLM tool call arguments were not an object name=%s type=%s",
                    name,
                    type(arguments).__name__,
                )
                return None
            return ToolCall(id=getattr(call, "id", "") or "", name=name, arguments=arguments)
        except Exception as exc:
            status = telemetry.STATUS_ERROR
            error_class = type(exc).__name__
            raise
        finally:
            await self._record_call(
                started=started,
                tokens=tokens,
                status=status,
                error_class=error_class,
                scope=scope,
            )

    async def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        messages = [{"role": "user", "content": prompt}]
        async for chunk in self.stream_chat(messages, system_prompt=system_prompt):
            if chunk.text:
                yield chunk.text

    def stream_chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
        tools: list[dict] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Stream a chat completion, yielding text deltas and any tool calls.

        Text deltas are yielded as they arrive. Tool-call fragments are
        accumulated per index and yielded once complete, after the stream ends.

        The scope is captured *at call time*, in the caller's context, and handed
        to the generator: a streaming turn yields between model chunks and the
        loop resumes each ``__anext__`` in a fresh task context, so a contextvar
        read when the stream finishes would be empty.
        """
        return self._stream_chat(
            messages,
            system_prompt=system_prompt,
            tools=tools,
            scope=telemetry.current_scope(),
        )

    async def _stream_chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
        tools: list[dict] | None = None,
        *,
        scope: telemetry.LLMCallScope | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """The stream generator. One telemetry row per call, failures included."""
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
            # Ask the provider to close the stream with a usage chunk: without
            # it no streaming call reports tokens at all, and the Assistant (the
            # primary interface) would have NULL token telemetry forever (#304).
            # Providers that do not support it simply omit the usage chunk, and
            # then the row keeps NULL tokens rather than a guess.
            "stream_options": {"include_usage": True},
            "timeout": DEFAULT_TIMEOUT_SECONDS,
            **self._provider_params(),
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        started = time.monotonic()
        tokens: tuple[int | None, int | None] = (None, None)
        status = telemetry.STATUS_OK
        error_class: str | None = None
        finished = False
        try:
            response = await acompletion(**kwargs)

            pending: dict[int, dict[str, str]] = {}
            async for chunk in response:
                tokens = _add_usage(tokens, getattr(chunk, "usage", None))
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    # The final usage-only chunk carries no choices.
                    continue
                delta = choices[0].delta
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
                        "LLM tool call arguments were not JSON name=%s raw_len=%d",
                        slot["name"],
                        len(raw_arguments or ""),
                    )
                    arguments = {}
                yield ChatChunk(
                    tool_call=ToolCall(id=slot["id"], name=slot["name"], arguments=arguments)
                )
            finished = True
        except Exception as exc:
            status = telemetry.STATUS_ERROR
            error_class = type(exc).__name__
            raise
        finally:
            if status == telemetry.STATUS_OK and not finished:
                # The consumer closed the stream before it completed (client
                # disconnect, cancellation, early break): not a successful call.
                status = telemetry.STATUS_ERROR
                error_class = "StreamAborted"
            await self._record_call(
                started=started,
                tokens=tokens,
                status=status,
                error_class=error_class,
                scope=scope,
            )


# Anthropic's server-side web search tool: the provider runs the searches and the
# reply is one finished message. ``max_uses`` bounds the cost of a single call.
ANTHROPIC_WEB_SEARCH_TOOL: dict[str, Any] = {
    "type": "web_search_20250305",
    "name": "web_search",
    "max_uses": 3,
}
WEB_SEARCH_TIMEOUT_SECONDS = 90.0


@runtime_checkable
class WebSearchClient(Protocol):
    """An ``LLMClient`` that can also answer from a live web search."""

    async def complete_with_web_search(
        self, prompt: str, system_prompt: str | None = None
    ) -> str: ...


async def _complete_with_web_search(
    client: "LiteLLMClient", prompt: str, system_prompt: str | None = None
) -> str:
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    kwargs: dict[str, Any] = {
        "model": client.model,
        "messages": messages,
        "api_key": client.api_key if client.api_key else None,
        "timeout": WEB_SEARCH_TIMEOUT_SECONDS,
        **client._provider_params(),
    }
    if client.provider == "anthropic":
        kwargs["tools"] = [dict(ANTHROPIC_WEB_SEARCH_TOOL)]
    else:
        # LiteLLM maps this to each provider's own search option; one that has
        # none rejects the call, which the caller treats as "no answer".
        kwargs["web_search_options"] = {"search_context_size": "medium"}

    logger.info("LLM web search call model=%s prompt_len=%d", client.model, len(prompt))
    scope = telemetry.current_scope()
    started = time.monotonic()
    tokens: tuple[int | None, int | None] = (None, None)
    status = telemetry.STATUS_OK
    error_class: str | None = None
    try:
        response = await asyncio.wait_for(
            _acompletion_with_retry(**kwargs), timeout=WEB_SEARCH_TIMEOUT_SECONDS
        )
        tokens = _add_usage(tokens, getattr(response, "usage", None))
        return response.choices[0].message.content or ""
    except Exception as exc:
        status = telemetry.STATUS_ERROR
        error_class = type(exc).__name__
        raise
    finally:
        await client._record_call(
            started=started, tokens=tokens, status=status, error_class=error_class, scope=scope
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
