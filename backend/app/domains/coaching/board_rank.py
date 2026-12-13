"""Model-ranked coach order for the board's SOMEDAY drawer (#6, round 2).

The deterministic comparator in ``tasks/whiteboard.py`` remains the fallback:
this module assembles grounded facts for every owned SOMEDAY card, asks the
configured LLM once to rank them by what deserves today, and validates the
answer strictly — every input card exactly once, no extras, one short warm
reason each. Any exception, malformed JSON, unknown/duplicate/missing id or an
empty answer falls back to the deterministic coach order and reasons.

Read-only: no task, signal-state, notification, bell or conversation writes.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import get_llm_client, strip_json_fences
from app.config import settings
from app.core.time import to_local, user_tz
from app.core.time import today as today_helper
from app.domains.tasks.models import Task
from app.domains.tasks.whiteboard import SOMEDAY_STATUSES, coach_reason, coach_sort_key

logger = logging.getLogger(__name__)

RankSource = Literal["model", "fallback"]


@dataclass(frozen=True)
class BoardRankEntry:
    task_id: str
    reason: str


@dataclass(frozen=True)
class BoardRankResult:
    date: date
    source: RankSource
    ranking: list[BoardRankEntry]
    generated_at: datetime


_SYSTEM_PROMPT = (
    "You are the user's warm, practical coach. Order their backlog by what "
    "genuinely deserves attention today. Be honest and kind: never shame, never "
    "use scores or streaks. Every card gets one short reason (under 12 words). "
    'Return ONLY valid JSON: {"ranking": [{"task_id": "...", "reason": '
    '"..."}]} with every supplied card exactly once.'
)


def _parked_days(task: Task, day: date, tz: ZoneInfo) -> int:
    if task.created_at is None:
        return 0
    return max(0, (day - to_local(task.created_at, tz).date()).days)


def _facts(tasks: list[Task], day: date, tz: ZoneInfo) -> list[dict[str, Any]]:
    facts = []
    for task in tasks:
        facts.append(
            {
                "task_id": task.id,
                "reference": f"T-{task.reference_number}",
                "title": task.title,
                "life_area": task.life_area,
                "estimated_minutes": task.estimated_minutes,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "deferred_count": task.deferred_count,
                "parked_days": _parked_days(task, day, tz),
                "carried": False,  # SOMEDAY cards are unscheduled by definition
            }
        )
    return facts


def _fallback(tasks: list[Task], day: date, tz: ZoneInfo) -> list[BoardRankEntry]:
    ordered = sorted(tasks, key=lambda task: coach_sort_key(task, day, tz))
    return [BoardRankEntry(task_id=task.id, reason=coach_reason(task, day, tz)) for task in ordered]


def _parse_ranking(text: str) -> dict[str, str]:
    """Parse and validate the model's ranking as ``task_id -> reason``.

    Raises ``ValueError`` for anything that is not a clean, complete ranking.
    """
    payload = json.loads(strip_json_fences(text))
    if not isinstance(payload, dict):
        raise ValueError("ranking payload is not an object")
    ranking = payload.get("ranking")
    if not isinstance(ranking, list) or not ranking:
        raise ValueError("ranking is empty or not a list")
    reasons: dict[str, str] = {}
    for item in ranking:
        if not isinstance(item, dict):
            raise ValueError("ranking entry is not an object")
        task_id = item.get("task_id")
        reason = item.get("reason")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("ranking entry has no task id")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("ranking entry has no reason")
        if task_id in reasons:
            raise ValueError(f"duplicate ranking entry: {task_id}")
        reasons[task_id] = reason.strip()
    return reasons


async def _model_ranking(
    facts: list[dict[str, Any]], expected_ids: set[str]
) -> list[BoardRankEntry]:
    """Ask the configured LLM once; raise on anything the validator rejects."""
    llm = get_llm_client(model=settings.planning_model)
    prompt = (
        "Cards to order (JSON), most deserving today first:\n"
        f"{json.dumps(facts, ensure_ascii=False)}\n\n"
        "Return the ranked JSON now."
    )
    text = await llm.complete(prompt, system_prompt=_SYSTEM_PROMPT, temperature=0)
    if not isinstance(text, str):
        raise ValueError("model returned a non-text ranking")
    reasons = _parse_ranking(text)
    if set(reasons) != expected_ids:
        raise ValueError("ranking does not cover exactly the supplied cards")
    return [BoardRankEntry(task_id=task_id, reason=reason) for task_id, reason in reasons.items()]


async def rank_board_backlog(
    db: AsyncSession, user_id: str, *, day: date | None = None
) -> BoardRankResult:
    """Rank the user's owned SOMEDAY cards, falling back deterministically.

    The caller gets the model order and reasons when the answer validates; any
    failure path returns the deterministic coach order with its own reasons.
    """
    tz = await user_tz(db, user_id)
    if day is None:
        day = await today_helper(db, user_id)

    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.scheduled_date.is_(None),
            Task.completed_at.is_(None),
            Task.status.in_(SOMEDAY_STATUSES),
        )
    )
    tasks = list(result.scalars().all())
    generated_at = datetime.now(UTC)
    if not tasks:
        return BoardRankResult(date=day, source="fallback", ranking=[], generated_at=generated_at)

    fallback = _fallback(tasks, day, tz)
    facts = _facts(sorted(tasks, key=lambda task: task.id), day, tz)
    expected_ids = {fact["task_id"] for fact in facts}
    try:
        ranking = await _model_ranking(facts, expected_ids)
    except Exception:
        logger.warning(
            "Board rank fell back to the deterministic order user=%s", user_id, exc_info=True
        )
        return BoardRankResult(
            date=day, source="fallback", ranking=fallback, generated_at=generated_at
        )
    return BoardRankResult(date=day, source="model", ranking=ranking, generated_at=generated_at)


__all__ = [
    "BoardRankEntry",
    "BoardRankResult",
    "RankSource",
    "rank_board_backlog",
]
