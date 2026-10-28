"""Semantic "is this a task the user already has?" check.

Every path that can manufacture a duplicate task asks this one question before
writing: the Assistant's ``tasks.create`` capability (chat), the REST create
route behind the Tasks UI, the extraction/fitness materializer and the Android
device quick-add route — all through the one creation service
(``domains/tasks/creation.py``). The decision is semantic — an LLM compares the
new task against the user's real task summaries — because titles that mean the
same thing rarely share words ("Finalise maid" vs "Finish the maid work"). The
deterministic pass here only bounds and ranks the candidate list so the prompt
stays small; it never decides a match. Candidates include the user's active
tasks and tasks completed inside the lookback window, because the *caller's*
policy (ADR-0039) treats an open match as a gate and a recently completed one
as context only.

The judge client is injected, never constructed here: the caller owns the model
tier (``Settings.task_similarity_model`` — the configured cheap tier), and the
call is measured through the T5 telemetry seam under the ``task_similarity``
purpose so its latency/tokens are attributable per create.

Failure policy: if the judge raises, an exact-normalised-title fallback still
surfaces the obvious match instead of silently creating one; the caller's
open-vs-completed policy then decides whether that match gates or informs.
"""

import logging
import re
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.active_tasks_context import ACTIVE_TASK_STATUSES, TASK_DUPLICATE_LOOKBACK_DAYS
from app.ai.llm import LLMClient
from app.ai.prompts import task_similarity_prompt
from app.ai.schemas import SimilarTaskJudgement
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

# Bound the prompt. Most users have fewer candidates than this; past it, the
# deterministic ranking picks the most plausible ones.
MAX_CANDIDATES = 40

# A judge match below this confidence is noise, not a duplicate.
MIN_CONFIDENCE = 0.6

# Fallback Jaccard threshold when the judge is unavailable.
FALLBACK_OVERLAP = 0.8

_WORD_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "do",
        "for",
        "from",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "our",
        "the",
        "this",
        "to",
        "with",
    }
)


class SimilarTaskSummary(BaseModel):
    """The minimal shape a caller shows the user: which task, and its state."""

    id: str
    reference_number: int
    title: str
    status: str
    scheduled_date: date | None = None
    completed_at: datetime | None = None


def _tokens(text: str) -> set[str]:
    return {word for word in _WORD_RE.findall(text.lower()) if word not in _STOPWORDS}


def _overlap(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _normalized_title(title: str) -> str:
    return " ".join(_WORD_RE.findall(title.lower()))


def _candidate_query(user_id: str):
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=TASK_DUPLICATE_LOOKBACK_DAYS)
    return (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            or_(Task.status.in_(ACTIVE_TASK_STATUSES), Task.completed_at >= cutoff),
        )
        .order_by(Task.updated_at.desc())
        .limit(200)
    )


def _rank_candidates(candidates: list[Task], new_text: str) -> list[Task]:
    """Most-plausible first, still recency-weighted, capped at the prompt size."""
    if len(candidates) <= MAX_CANDIDATES:
        return candidates
    new_tokens = _tokens(new_text)
    scored = sorted(
        candidates,
        key=lambda task: _overlap(new_tokens, _tokens(task.title)),
        reverse=True,
    )
    return scored[:MAX_CANDIDATES]


def _summary(task: Task) -> SimilarTaskSummary:
    return SimilarTaskSummary(
        id=task.id,
        reference_number=task.reference_number,
        title=task.title,
        status=task.status,
        scheduled_date=task.scheduled_date,
        completed_at=task.completed_at,
    )


def _fallback_matches(candidates: list[Task], title: str) -> list[SimilarTaskSummary]:
    """Judge-outage safety net: exact normalised title or near-total overlap."""
    wanted = _normalized_title(title)
    wanted_tokens = _tokens(title)
    matches = [
        task
        for task in candidates
        if (wanted and _normalized_title(task.title) == wanted)
        or _overlap(wanted_tokens, _tokens(task.title)) >= FALLBACK_OVERLAP
    ]
    return [_summary(task) for task in matches]


def _judge_scope(user_id: str, db: AsyncSession):
    """Label the judge call for T5 telemetry, keeping the ambient turn's linkage.

    The create may be running inside an Assistant turn; that turn's scope owns
    the conversation/message identity. This narrows the purpose without losing
    it, so ``task_similarity`` rows are attributable to the turn that paid them.
    """
    ambient = telemetry.current_scope()
    return telemetry.llm_call_scope(
        telemetry.PURPOSE_TASK_SIMILARITY,
        user_id=user_id,
        conversation_id=ambient.conversation_id if ambient else None,
        message_id=ambient.message_id if ambient else None,
        step_index=ambient.step_index if ambient else None,
        tool_name=ambient.tool_name if ambient else None,
        session=db,
        sink=ambient.sink if ambient else None,
    )


async def find_similar_tasks(
    db: AsyncSession,
    user_id: str,
    *,
    title: str,
    description: str | None = None,
    llm: LLMClient,
) -> list[SimilarTaskSummary]:
    """Return the user's tasks that mean the same thing as ``title``.

    Empty means "nothing similar". Any returned row is the caller's to interpret
    under ADR-0039's policy: an open match gates the create, a recently completed
    one is context. The client is required so its model tier is chosen by the
    caller, never silently here.
    """
    if not title.strip():
        return []

    candidates = list((await db.scalars(_candidate_query(user_id))).all())
    if not candidates:
        return []

    new_text = f"{title} {(description or '').strip()}".strip()
    ranked = _rank_candidates(candidates, new_text)

    system, prompt = task_similarity_prompt(
        {"title": title.strip(), "description": (description or "").strip()[:500] or None},
        [
            {
                "id": task.id,
                "title": task.title,
                "status": task.status,
                "scheduled_date": task.scheduled_date.isoformat() if task.scheduled_date else None,
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            }
            for task in ranked
        ],
    )

    try:
        with _judge_scope(user_id, db):
            result = await llm.complete(
                prompt,
                response_model=SimilarTaskJudgement,
                system_prompt=system,
                temperature=0,
            )
    except Exception:
        logger.exception(
            "Task similarity judge failed user=%s title=%.80s; using exact fallback",
            user_id,
            title,
        )
        return _fallback_matches(ranked, title)

    by_id = {task.id: task for task in ranked}
    matched: list[tuple[float, Task]] = []
    seen: set[str] = set()
    for decision in result.matches:
        task = by_id.get(decision.task_id)
        if task is None or task.id in seen or decision.confidence < MIN_CONFIDENCE:
            continue
        seen.add(task.id)
        matched.append((decision.confidence, task))

    matched.sort(key=lambda pair: (pair[1].status in ACTIVE_TASK_STATUSES, pair[0]), reverse=True)
    return [_summary(task) for _confidence, task in matched]
