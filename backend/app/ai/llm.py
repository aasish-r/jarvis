import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import TypeVar

import litellm
from litellm import acompletion
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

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

    async def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        messages = [{"role": "user", "content": prompt}]
        async for delta in self.stream_chat(messages, system_prompt=system_prompt):
            yield delta

    async def stream_chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        """Stream a multi-turn chat completion, yielding text deltas."""
        full_messages: list[dict] = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        logger.info("LLM stream model=%s messages=%d", self.model, len(full_messages))
        response = await acompletion(
            model=self.model,
            messages=full_messages,
            api_key=self.api_key if self.api_key else None,
            stream=True,
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        async for chunk in response:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
