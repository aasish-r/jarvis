"""One runner for the structured LLM calls behind the assistant.

Every prompt wrapper does the same four things: render a system+user prompt from
typed input, ask the `LLMClient` for a pydantic output, audit that output, and
hand it back. `LLMTask` performs those steps once. Prompt text stays with the
module that owns it; each wrapper builds one `LLMTask` and keeps its public
function name and signature.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel

from app.ai.llm import LLMClient


@dataclass(frozen=True)
class Prompt:
    """A rendered system/user prompt pair."""

    system: str
    user: str


@dataclass(frozen=True)
class LLMTask[InputT, OutputT: BaseModel]:
    """Render input to a prompt, complete it, parse the model, audit the output.

    `audit` is the deterministic post-parse step some tasks need (normalising a
    field, dropping hallucinated ids); it returns the value the caller gets.
    """

    render: Callable[[InputT], Prompt]
    response_model: type[OutputT]
    temperature: float | None = None
    audit: Callable[[InputT, OutputT], OutputT] | None = None

    async def run(self, llm: LLMClient, payload: InputT) -> OutputT:
        prompt = self.render(payload)
        if self.temperature is None:
            output = cast(
                OutputT,
                await llm.complete(
                    prompt.user,
                    response_model=self.response_model,
                    system_prompt=prompt.system,
                ),
            )
        else:
            output = cast(
                OutputT,
                await llm.complete(
                    prompt.user,
                    response_model=self.response_model,
                    system_prompt=prompt.system,
                    temperature=self.temperature,
                ),
            )
        if self.audit is not None:
            output = self.audit(payload, output)
        return output
