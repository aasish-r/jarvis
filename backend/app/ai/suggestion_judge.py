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
    extended: bool,
    valid_records: set[tuple[str, str]],
    valid_task_ids: set[str],
) -> list[JudgeDecision]:
    existing_ids = {s.id for s in existing}
    seen_indices: set[int] = set()
    cleaned: list[JudgeDecision] = []

    # Build set of indices that were sent to the LLM. In extended mode every
    # item is sent (records/active tasks may match any type); otherwise only
    # items of shared types.
    if extended:
        eligible_indices = set(range(len(new_items)))
    else:
        eligible_indices = {i for i, item in enumerate(new_items) if item.type in shared_types}

    for d in raw_decisions:
        if d.new_index in seen_indices:
            continue  # drop duplicate
        if d.new_index not in eligible_indices:
            continue  # LLM returned an index we didn't ask about
        seen_indices.add(d.new_index)
        match_id = d.match_id if d.match_id in existing_ids else None
        matched_record = _validated_matched_record(d.matched_record, valid_records, valid_task_ids)
        merge_preferred = None if match_id is None and matched_record is None else d.merge_preferred
        cleaned.append(
            JudgeDecision(
                new_index=d.new_index,
                match_id=match_id,
                merge_preferred=merge_preferred,
                matched_record=matched_record,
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


def _validated_matched_record(
    matched_record: dict | None,
    valid_records: set[tuple[str, str]],
    valid_task_ids: set[str],
) -> dict | None:
    """Drop a matched_record the model invented, mirroring match_id validation."""
    if not matched_record:
        return None
    kind = matched_record.get("kind")
    record_id = matched_record.get("id")
    if not kind or not record_id:
        return None
    if kind == "task" and record_id in valid_task_ids:
        return {"kind": "task", "id": record_id}
    if (kind, record_id) in valid_records:
        return {"kind": kind, "id": record_id}
    return None


@dataclass(frozen=True)
class _JudgeInput:
    existing: list
    new_items: list[ExtractedItem]
    shared_types: set[str]
    extended: bool
    valid_records: set[tuple[str, str]]
    valid_task_ids: set[str]
    existing_payload: list[dict]
    new_payload: list[dict]
    records_payload: list[dict]
    active_tasks_payload: list[dict]


def _render_judge(payload: _JudgeInput) -> Prompt:
    system, user = suggestion_judge_prompt(
        payload.existing_payload,
        payload.new_payload,
        records=payload.records_payload,
        active_tasks=payload.active_tasks_payload,
    )
    return Prompt(system=system, user=user)


def _audit_judge(payload: _JudgeInput, result: JudgeResult) -> JudgeResult:
    return JudgeResult(
        decisions=_validate_decisions(
            result.decisions,
            payload.existing,
            payload.new_items,
            payload.shared_types,
            payload.extended,
            payload.valid_records,
            payload.valid_task_ids,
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
        records: list[dict] | None = None,
        active_tasks: list[dict] | None = None,
    ) -> list[JudgeDecision]:
        if not new_items:
            return []

        records = records or []
        active_tasks = active_tasks or []
        extended = bool(records) or bool(active_tasks)

        existing_types = {s.type for s in existing}
        new_types = {item.type for item in new_items}
        shared_types = existing_types & new_types
        if not shared_types and not extended:
            logger.info(
                "Judge skipped: no shared types (existing=%s new=%s)",
                existing_types,
                new_types,
            )
            return []
        if not existing and not extended:
            return []

        # In extended mode every item is sent, because records and active tasks
        # are not suggestions and may match any item type. Otherwise only items
        # whose type appears on both sides are sent, to keep the prompt small.
        def _keep(item_type: str) -> bool:
            return extended or item_type in shared_types

        existing_payload = [
            {
                "id": s.id,
                "type": s.type,
                "status": s.status,
                "body_text": s.body_text,
                "parsed_data": s.parsed_data,
            }
            for s in existing
            if _keep(s.type)
        ]
        new_payload = [
            {
                "index": i,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
            }
            for i, item in enumerate(new_items)
            if _keep(item.type)
        ]

        if not new_payload:
            return []
        if not existing_payload and not extended:
            return []

        valid_records = {(r["kind"], r["id"]) for r in records}
        valid_task_ids = {t["id"] for t in active_tasks}

        logger.info(
            "Judge calling LLM existing=%d new=%d records=%d active_tasks=%d shared_types=%s",
            len(existing_payload),
            len(new_payload),
            len(records),
            len(active_tasks),
            shared_types,
        )
        result = await _JUDGE.run(
            self.llm,
            _JudgeInput(
                existing=existing,
                new_items=new_items,
                shared_types=shared_types,
                extended=extended,
                valid_records=valid_records,
                valid_task_ids=valid_task_ids,
                existing_payload=existing_payload,
                new_payload=new_payload,
                records_payload=records,
                active_tasks_payload=active_tasks,
            ),
        )
        return result.decisions
