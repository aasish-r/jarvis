import logging
from dataclasses import dataclass

from app.ai.llm import LLMClient
from app.ai.prompts import suggestion_judge_prompt
from app.ai.runner import LLMTask, Prompt
from app.ai.schemas import ExtractedItem, JudgeDecision, JudgeResult

logger = logging.getLogger(__name__)


def _validate_decisions(
    raw_decisions: list[JudgeDecision],
    existing: list,
    new_items: list[ExtractedItem],
    shared_types: set[str],
) -> list[JudgeDecision]:
    existing_ids = {s.id for s in existing}
    seen_indices: set[int] = set()
    cleaned: list[JudgeDecision] = []

    # Build set of indices that were sent to the LLM (items of shared types)
    eligible_indices = {i for i, item in enumerate(new_items) if item.type in shared_types}

    for d in raw_decisions:
        if d.new_index in seen_indices:
            continue  # drop duplicate
        if d.new_index not in eligible_indices:
            continue  # LLM returned an index we didn't ask about
        seen_indices.add(d.new_index)
        match_id = d.match_id if d.match_id in existing_ids else None
        cleaned.append(
            JudgeDecision(
                new_index=d.new_index,
                match_id=match_id,
                merge_preferred=d.merge_preferred if match_id else None,
            )
        )

    # Fill in missing eligible indices with no-match decisions
    missing = eligible_indices - seen_indices
    for i in sorted(missing):
        cleaned.append(JudgeDecision(new_index=i, match_id=None, merge_preferred=None))

    # Non-eligible indices (items whose type didn't appear on both sides)
    # are NOT added here — the caller treats their absence as "no match".
    # But for the contract guarantee that every new_index has a decision
    # if we returned any decisions, we also add no-match for them.
    for i in range(len(new_items)):
        if i in eligible_indices:
            continue
        if any(c.new_index == i for c in cleaned):
            continue
        cleaned.append(JudgeDecision(new_index=i, match_id=None, merge_preferred=None))

    return sorted(cleaned, key=lambda c: c.new_index)


@dataclass(frozen=True)
class _JudgeInput:
    existing: list
    new_items: list[ExtractedItem]
    shared_types: set[str]
    existing_payload: list[dict]
    new_payload: list[dict]


def _render_judge(payload: _JudgeInput) -> Prompt:
    system, user = suggestion_judge_prompt(payload.existing_payload, payload.new_payload)
    return Prompt(system=system, user=user)


def _audit_judge(payload: _JudgeInput, result: JudgeResult) -> JudgeResult:
    return JudgeResult(
        decisions=_validate_decisions(
            result.decisions, payload.existing, payload.new_items, payload.shared_types
        )
    )


_JUDGE = LLMTask(render=_render_judge, response_model=JudgeResult, audit=_audit_judge)


class SuggestionJudge:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def judge(
        self,
        existing: list,  # list[Suggestion] — typed as list to avoid circular import
        new_items: list[ExtractedItem],
    ) -> list[JudgeDecision]:
        if not existing or not new_items:
            return []

        existing_types = {s.type for s in existing}
        new_types = {item.type for item in new_items}
        shared_types = existing_types & new_types
        if not shared_types:
            logger.info(
                "Judge skipped: no shared types (existing=%s new=%s)",
                existing_types,
                new_types,
            )
            return []

        # Only send items whose type appears on both sides to keep the prompt small.
        existing_payload = [
            {
                "id": s.id,
                "type": s.type,
                "status": s.status,
                "body_text": s.body_text,
                "parsed_data": s.parsed_data,
            }
            for s in existing
            if s.type in shared_types
        ]
        new_payload = [
            {
                "index": i,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
            }
            for i, item in enumerate(new_items)
            if item.type in shared_types
        ]

        if not existing_payload or not new_payload:
            return []

        logger.info(
            "Judge calling LLM existing=%d new=%d shared_types=%s",
            len(existing_payload),
            len(new_payload),
            shared_types,
        )
        result = await _JUDGE.run(
            self.llm,
            _JudgeInput(
                existing=existing,
                new_items=new_items,
                shared_types=shared_types,
                existing_payload=existing_payload,
                new_payload=new_payload,
            ),
        )
        return result.decisions
