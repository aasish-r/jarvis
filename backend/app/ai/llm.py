import json
import logging
import re
from collections.abc import AsyncIterator
from typing import TypeVar

from litellm import acompletion
from pydantic import BaseModel

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(.*?)\n?\s*```", re.DOTALL)

DEFAULT_TIMEOUT_SECONDS = 30.0


def _strip_json_fences(text: str) -> str:
    m = _FENCE_RE.search(text)
    return m.group(1).strip() if m else text.strip()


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
        response = await acompletion(**kwargs)
        content = response.choices[0].message.content
        logger.debug("LLM response len=%d", len(content))

        if response_model is not None:
            try:
                parsed = json.loads(_strip_json_fences(content))
                return response_model.model_validate(parsed)
            except (json.JSONDecodeError, Exception) as exc:
                logger.error(
                    "LLM response parse failed model=%s error=%s content=%.200s",
                    self.model,
                    exc,
                    content,
                )
                raise

        return content

    async def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        logger.info("LLM stream model=%s prompt_len=%d", self.model, len(prompt))
        response = await acompletion(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
            stream=True,
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        async for chunk in response:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
