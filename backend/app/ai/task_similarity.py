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
as context only. A live repeating series with no open occurrence row is a
candidate too, as an open item dated at its next occurrence: a rule whose first
day is still ahead (or whose last day is already done) has no open row, and
without it every retry of "remind me on the 1st" silently created another series
(the 2026-11-03 "Pay for car cleaning" ×5 incident).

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
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.active_tasks_context import ACTIVE_TASK_STATUSES, TASK_DUPLICATE_LOOKBACK_DAYS
from app.ai.llm import LLMClient
from app.ai.prompts import task_similarity_prompt
from app.ai.schemas import SimilarTaskJudgement
from app.core.recurrence import RecurrenceRule, next_occurrence
from app.core.time import today as user_today
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.quota import is_quota_series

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
    """The minimal shape a caller shows the user: which task, and its state.

    A repeating series with no open occurrence row is summarised by its anchor:
    ``id`` and ``series_id`` are the series id, ``reference_number`` is None (no
    row exists to number) and ``scheduled_date`` is its next occurrence (None for
    a quota, which names no day).
    """

    id: str
    reference_number: int | None = None
    title: str
    status: str
    scheduled_date: date | None = None
    completed_at: datetime | None = None
    series_id: str | None = None


@dataclass(frozen=True)
class _Candidate:
    """One thing the user already has: an ordinary task row or a row-less series."""

    id: str
    title: str
    status: str
    reference_number: int | None = None
    scheduled_date: date | None = None
    completed_at: datetime | None = None
    series_id: str | None = None

    @classmethod
    def from_task(cls, task: Task) -> "_Candidate":
        return cls(
            id=task.id,
            title=task.title,
            status=task.status,
            reference_number=task.reference_number,
            scheduled_date=task.scheduled_date,
            completed_at=task.completed_at,
            series_id=task.series_id,
        )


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


def _series_rule(series: TaskSeries) -> RecurrenceRule:
    """The anchor's stored rule.

    Mirrors ``tasks.recurrence.series_rule``, which cannot be imported here: that
    module imports the tasks schemas, and they import this module.
    """
    return RecurrenceRule(
        freq=series.freq,
        interval=series.interval,
        dow_mask=series.dow_mask,
        month_day=series.month_day,
        until=series.until,
        count=series.count,
        start_date=series.start_date,
    )


async def _series_candidates(
    db: AsyncSession, user_id: str, task_candidates: list[Task]
) -> list[_Candidate]:
    """Live series the user has but no open occurrence row represents.

    A series with an open row is already a candidate through that row. One
    without (a future first day, today's day already crossed off, or a quota
    that names no day) would otherwise be invisible to the check.
    """
    represented = {
        task.series_id
        for task in task_candidates
        if task.series_id is not None and task.status in ACTIVE_TASK_STATUSES
    }
    result = await db.execute(
        select(TaskSeries).where(TaskSeries.user_id == user_id, TaskSeries.ended_at.is_(None))
    )
    today_d: date | None = None
    candidates: list[_Candidate] = []
    for series in result.scalars().all():
        if series.id in represented:
            continue
        next_day: date | None = None
        if not is_quota_series(series):
            if today_d is None:
                today_d = await user_today(db, user_id)
            next_day = next_occurrence(_series_rule(series), today_d)
            if next_day is None:
                continue  # spent by until/count: nothing is still coming
        candidates.append(
            _Candidate(
                id=series.id,
                title=series.title,
                status="scheduled",
                scheduled_date=next_day,
                series_id=series.id,
            )
        )
    return candidates


def _rank_candidates(candidates: list[_Candidate], new_text: str) -> list[_Candidate]:
    """Most-plausible first, still recency-weighted, capped at the prompt size."""
    if len(candidates) <= MAX_CANDIDATES:
        return candidates
    new_tokens = _tokens(new_text)
    scored = sorted(
        candidates,
        key=lambda candidate: _overlap(new_tokens, _tokens(candidate.title)),
        reverse=True,
    )
    return scored[:MAX_CANDIDATES]


def _summary(candidate: _Candidate) -> SimilarTaskSummary:
    return SimilarTaskSummary(
        id=candidate.id,
        reference_number=candidate.reference_number,
        title=candidate.title,
        status=candidate.status,
        scheduled_date=candidate.scheduled_date,
        completed_at=candidate.completed_at,
        series_id=candidate.series_id,
    )


def _fallback_matches(candidates: list[_Candidate], title: str) -> list[SimilarTaskSummary]:
    """Judge-outage safety net: exact normalised title or near-total overlap."""
    wanted = _normalized_title(title)
    wanted_tokens = _tokens(title)
    matches = [
        candidate
        for candidate in candidates
        if (wanted and _normalized_title(candidate.title) == wanted)
        or _overlap(wanted_tokens, _tokens(candidate.title)) >= FALLBACK_OVERLAP
    ]
    return [_summary(candidate) for candidate in matches]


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

    tasks = list((await db.scalars(_candidate_query(user_id))).all())
    candidates = [_Candidate.from_task(task) for task in tasks]
    candidates += await _series_candidates(db, user_id, tasks)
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

    by_id = {candidate.id: candidate for candidate in ranked}
    matched: list[tuple[float, _Candidate]] = []
    seen: set[str] = set()
    for decision in result.matches:
        task = by_id.get(decision.task_id)
        if task is None or task.id in seen or decision.confidence < MIN_CONFIDENCE:
            continue
        seen.add(task.id)
        matched.append((decision.confidence, task))

    matched.sort(key=lambda pair: (pair[1].status in ACTIVE_TASK_STATUSES, pair[0]), reverse=True)
    return [_summary(task) for _confidence, task in matched]
