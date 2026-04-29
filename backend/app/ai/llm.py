import json
from collections.abc import AsyncIterator
from typing import TypeVar

from litellm import acompletion
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LiteLLMClient:
    def __init__(self, model: str, api_key: str = ""):
        self.model = model
        self.api_key = api_key

    async def complete(
        self,
        prompt: str,
        response_model: type[T] | None = None,
        system_prompt: str | None = None,
    ) -> str | T:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await acompletion(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
        )
        content = response.choices[0].message.content

        if response_model is not None:
            # TODO(phase2): switch to LiteLLM's native response_format=response_model and
            # catch JSONDecodeError / ValidationError with a domain-specific LLMExtractionError
            # that preserves the raw content for audit logging.
            parsed = json.loads(content)
            return response_model.model_validate(parsed)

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

        response = await acompletion(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
            stream=True,
        )
        async for chunk in response:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
