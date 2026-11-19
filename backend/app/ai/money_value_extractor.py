"""Decide whether a purchase comment states a durable spending value.

The same pattern as the planner's feedback-to-learning extractor: one cheap
structured LLM task, typed output, failures swallowed. The comment is the owner's
own words, so the output is a short neutral statement the Assistant can reuse as
advice context (ADR-0048 addendum); ordinary comments produce nothing.
"""

import logging
from dataclasses import dataclass

from pydantic import BaseModel

from app.ai.llm import LLMClient
from app.ai.prompts import money_value_prompt
from app.ai.runner import LLMTask, Prompt

logger = logging.getLogger(__name__)

# Memory text is capped at 500; a distilled value is short by design.
MAX_VALUE_CHARS = 500


class MoneyValueDraft(BaseModel):
    durable: bool
    value: str = ""


@dataclass(frozen=True)
class _MoneyValueInput:
    expense: dict
    comment: str


def _render(payload: _MoneyValueInput) -> Prompt:
    system, user = money_value_prompt(payload.expense, payload.comment)
    return Prompt(system=system, user=user)


def _audit(_payload: _MoneyValueInput, output: MoneyValueDraft) -> MoneyValueDraft:
    value = " ".join(output.value.split())[:MAX_VALUE_CHARS].strip()
    return MoneyValueDraft(durable=output.durable and bool(value), value=value)


_EXTRACT_VALUE = LLMTask(render=_render, response_model=MoneyValueDraft, audit=_audit)


class MoneyValueExtractor:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def extract(self, expense: dict, comment: str) -> str | None:
        """The distilled value, or ``None`` for an ordinary comment or a failed call."""
        comment = (comment or "").strip()
        if not comment:
            return None
        logger.info("Extracting money value from purchase comment len=%d", len(comment))
        try:
            draft = await _EXTRACT_VALUE.run(self.llm, _MoneyValueInput(expense, comment))
        except Exception:
            logger.exception("Money value extraction LLM call failed")
            return None
        return draft.value if draft.durable else None
