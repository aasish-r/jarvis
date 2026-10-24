import logging
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.ai.llm import LLMClient
from app.core.time import to_local

logger = logging.getLogger(__name__)


class GenericRealityGuidelineAudit(BaseModel):
    guideline_id: str
    status: Literal["compliant", "violated"]
    reasoning: str


class GenericRealityAuditResponse(BaseModel):
    audits: list[GenericRealityGuidelineAudit] = Field(default_factory=list)


class GuidelineEvaluator:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def audit_generic_reality(
        self,
        day_blocks: list[Any],
        sleep_logs: Any,
        generic_guidelines: list[Any],
        *,
        tz: ZoneInfo | None = None,
    ) -> dict[str, dict]:
        """Audit daily reality (day blocks & sleep logs) against generic guidelines."""
        if not generic_guidelines:
            return {}

        blocks_str = ""
        for idx, b in enumerate(day_blocks):
            # Formats like start/end datetimes. Since they can be TimeBlock objects,
            # we format them nicely.
            starts_at_str = ""
            ends_at_str = ""
            # Stored instants are UTC; audit against the user's wall clock (#201).
            if getattr(b, "starts_at", None):
                starts_at_str = (
                    to_local(b.starts_at, tz) if tz is not None else b.starts_at
                ).strftime("%H:%M")
            if getattr(b, "ends_at", None):
                ends_at_str = (to_local(b.ends_at, tz) if tz is not None else b.ends_at).strftime(
                    "%H:%M"
                )

            blocks_str += (
                f"- Block {idx}: {starts_at_str}-{ends_at_str} | "
                f"Title: {getattr(b, 'title', '')} | "
                f"Type: {getattr(b, 'block_type', '')} | "
                f"Category: {getattr(b, 'effort_category', 'none') or 'none'} | "
                f"Status: {getattr(b, 'status', '')}"
            )
            if getattr(b, "notes", None):
                blocks_str += f" | Notes: {b.notes}"
            blocks_str += "\n"

        sleep_log = (
            sleep_logs[0] if isinstance(sleep_logs, list) else (sleep_logs if sleep_logs else None)
        )

        sleep_info = ""
        if sleep_log:
            bed = getattr(sleep_log, "bed_time", "none") or "none"
            wake = getattr(sleep_log, "wake_time", "none") or "none"
            qual = getattr(sleep_log, "quality_score", "none") or "none"
            nap = getattr(sleep_log, "nap_minutes", "none") or "none"
            sleep_info += f"Bed time: {bed}\n"
            sleep_info += f"Wake time: {wake}\n"
            sleep_info += f"Quality score: {qual}\n"
            sleep_info += f"Nap minutes: {nap}\n"
            if getattr(sleep_log, "notes", None):
                sleep_info += f"Notes: {sleep_log.notes}\n"
        else:
            sleep_info = "No sleep log recorded for today."

        guidelines_str = ""
        for g in generic_guidelines:
            g_id = getattr(g, "guideline_id", None) or getattr(g, "id", None)
            is_hard = getattr(g, "is_hard", False)
            params = getattr(g, "params", {})
            if isinstance(params, dict):
                text = params.get("text", "")
            else:
                text = getattr(params, "text", "")
            if not text and getattr(g, "generic", None):
                text = g.generic.text

            guidelines_str += f"- Guideline ID: {g_id} (Hard: {is_hard}) | Instruction: {text}\n"

        system_prompt = (
            "You are an expert daily reality auditor. Your task is to check if a user's\n"
            "actual daily reality (based on scheduled blocks and sleep logs) complied\n"
            "with their generic guidelines or violated them. Return compliant/violated and reasons."
        )

        prompt = (
            f"Daily Scheduled/Actual Blocks:\n{blocks_str}\n"
            f"Sleep Log:\n{sleep_info}\n"
            f"Active Generic Guidelines:\n{guidelines_str}\n"
            "For each guideline, evaluate whether reality is compliant or violated.\n"
            "Return the audits list matching the required JSON schema."
        )

        try:
            response = await self.llm.complete(
                prompt=prompt,
                system_prompt=system_prompt,
                response_model=GenericRealityAuditResponse,
                temperature=0.0,
            )
        except Exception:
            logger.exception("LLM generic reality audit failed")
            return {}

        return {
            audit.guideline_id: {
                "status": audit.status,
                "reasoning": audit.reasoning,
            }
            for audit in response.audits
        }


async def audit_generic_reality(
    llm: LLMClient,
    day_blocks: list[Any],
    sleep_logs: Any,
    generic_guidelines: list[Any],
    *,
    tz: ZoneInfo | None = None,
) -> dict[str, dict]:
    evaluator = GuidelineEvaluator(llm)
    return await evaluator.audit_generic_reality(day_blocks, sleep_logs, generic_guidelines, tz=tz)
