import logging
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.ai.llm import LiteLLMClient
from app.core.time import to_local
from app.domains.planner.schemas import RuleViolation

logger = logging.getLogger(__name__)


class GenericViolationLLMResponse(BaseModel):
    guideline_id: str
    block_index: int | None = None
    reason: str


class GenericPlanValidationResponse(BaseModel):
    violations: list[GenericViolationLLMResponse] = Field(default_factory=list)


class GenericRealityGuidelineAudit(BaseModel):
    guideline_id: str
    status: Literal["compliant", "violated"]
    reasoning: str


class GenericRealityAuditResponse(BaseModel):
    audits: list[GenericRealityGuidelineAudit] = Field(default_factory=list)


class GuidelineEvaluator:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def validate_generic_plan(
        self,
        proposed_blocks: list[Any],
        generic_guidelines: list[Any],
    ) -> list[RuleViolation]:
        """Validate proposed plan blocks against active generic guidelines."""
        if not generic_guidelines:
            return []

        blocks_str = ""
        for idx, b in enumerate(proposed_blocks):
            blocks_str += (
                f"- Block {idx}: {getattr(b, 'starts_at', '')}-{getattr(b, 'ends_at', '')} | "
                f"Type: {getattr(b, 'block_type', '')} | "
                f"Category: {getattr(b, 'effort_category', 'none') or 'none'} | "
                f"Area: {getattr(b, 'life_area', 'none')} | "
                f"Tasks: {getattr(b, 'task_ids', [])} | "
                f"Reasoning: {getattr(b, 'reasoning', '')}\n"
            )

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
            "You are an expert day planner auditor. Your task is to check if a proposed day plan\n"
            "violates any of the user's generic guidelines. A guideline is violated if the\n"
            "proposed blocks contradict the guideline's instruction.\n"
            "Analyze the proposed blocks and guidelines, then return a list of violations."
        )

        prompt = (
            f"Proposed Day Plan Blocks:\n{blocks_str}\n"
            f"Active Generic Guidelines:\n{guidelines_str}\n"
            "Identify any guidelines that are violated by the proposed day plan. "
            "Return the list of violations matching the required JSON schema."
        )

        try:
            response = await self.llm.complete(
                prompt=prompt,
                system_prompt=system_prompt,
                response_model=GenericPlanValidationResponse,
                temperature=0.0,
            )
        except Exception:
            logger.exception("LLM generic plan validation failed")
            return []

        violations = []
        for v in response.violations:
            # Find the matching guideline to get the original text
            target_guideline = None
            for g in generic_guidelines:
                g_id = getattr(g, "guideline_id", None) or getattr(g, "id", None)
                if str(g_id) == str(v.guideline_id):
                    target_guideline = g
                    break

            summary = ""
            if target_guideline:
                params = getattr(target_guideline, "params", {})
                if isinstance(params, dict):
                    summary = params.get("text", "")
                else:
                    summary = getattr(params, "text", "")
                if not summary and getattr(target_guideline, "generic", None):
                    summary = target_guideline.generic.text

            violations.append(
                RuleViolation(
                    gcal_event_id=v.guideline_id,  # store guideline_id here
                    time_block_id=str(v.block_index) if v.block_index is not None else None,
                    summary=summary,
                    reason=v.reason,
                )
            )

        return violations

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


async def validate_generic_plan(
    llm: LiteLLMClient,
    proposed_blocks: list[Any],
    generic_guidelines: list[Any],
) -> list[RuleViolation]:
    evaluator = GuidelineEvaluator(llm)
    return await evaluator.validate_generic_plan(proposed_blocks, generic_guidelines)


async def audit_generic_reality(
    llm: LiteLLMClient,
    day_blocks: list[Any],
    sleep_logs: Any,
    generic_guidelines: list[Any],
    *,
    tz: ZoneInfo | None = None,
) -> dict[str, dict]:
    evaluator = GuidelineEvaluator(llm)
    return await evaluator.audit_generic_reality(day_blocks, sleep_logs, generic_guidelines, tz=tz)
