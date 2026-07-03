"""LLM prose layer for focus coach suggestions."""

import json
import logging

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient
from app.ai.prompts import WITNESS_FRAMING
from app.domains.mental.schemas import FocusSignal

logger = logging.getLogger(__name__)

COMPOSE_SYSTEM = (
    f"{WITNESS_FRAMING}\n\n"
    "You word one focus-coach insight for the user. You are given a deterministic "
    "signal and a little trend context. Rewrite the headline and body so they sound "
    "warm and specific, never clinical.\n\n"
    "- Keep the headline to one short line.\n"
    "- Keep the body to 1-2 sentences.\n"
    "- Ground it in the evidence without parroting the evidence string.\n"
    "- Do not invent numbers outside the provided signal and trend context.\n\n"
    'Return JSON: {"headline": "<one line>", "body": "<1-2 sentences>"}'
)


class ComposedSuggestion(BaseModel):
    headline: str
    body: str


class FocusCoachComposer:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def compose(self, signal: FocusSignal, *, trend_context: dict) -> ComposedSuggestion:
        user_msg = (
            f"signal_kind: {signal.kind}\n"
            f"signal_headline: {signal.headline}\n"
            f"signal_body: {signal.body}\n"
            f"evidence_source: {signal.evidence}\n"
            f"comparison: {json.dumps(signal.comparison, default=str)}\n"
            f"trend_context: {json.dumps(trend_context, default=str)}\n"
        )
        logger.info("Composing focus coach prose kind=%s", signal.kind)
        return await self.llm.complete(
            user_msg,
            response_model=ComposedSuggestion,
            system_prompt=COMPOSE_SYSTEM,
        )
