import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.ai.prompts import weekly_summary_prompt
from app.ai.schemas import WeeklySummaryResult
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.domains.coaching.commitments import open_commitments_in_week
from app.domains.goals.models import Goal, GoalProgress
from app.domains.settings.service import get_or_create
from app.domains.weekly_summaries.models import WeeklySummary

logger = logging.getLogger(__name__)

#: The first week whose ``promises`` are a live view over open commitments
#: (#189). Weeks that start before this Monday are history: their stored JSON is
#: frozen and is what the summary keeps returning, because rewriting a past
#: week's report from today's promise table would invent a past that never
#: happened. 2026-10-12 is the week the review was reading when the view shipped
#: (the week before the release), so every week generated from then on reads
#: commitments.
PROMISES_VIEW_SINCE = date(2026, 10, 12)


async def _compute_wellbeing_week(
    db: AsyncSession, user_id: str, week_start: date, week_end: date
) -> dict | None:
    """Compute the wellbeing block for a weekly summary, or None when no data.

    Reads through the wellbeing service boundary; never touches wellbeing tables
    directly. Returns the top 5 categories and top 3 distractions for the week,
    or None when the user has zero active seconds across the range.
    """
    try:
        from app.domains.wellbeing.service import summary as wellbeing_summary

        ws = await wellbeing_summary(db, user_id, week_start, week_end)
    except Exception:
        logger.exception("Failed to load wellbeing context user=%s", user_id)
        return None

    if ws["totals"]["active_seconds"] == 0:
        return None
    return {
        "active_minutes": ws["totals"]["active_seconds"] // 60,
        "by_category": ws["by_category"][:5],
        "top_distractions": [
            {"domain": d["domain"], "minutes": d["active_seconds"] // 60}
            for d in ws["by_domain"][:3]
        ],
    }


async def _attach_wellbeing(
    db: AsyncSession, user_id: str, summary: WeeklySummary
) -> WeeklySummary:
    week_end = summary.week_start + timedelta(days=6)
    summary.wellbeing_week = await _compute_wellbeing_week(
        db, user_id, summary.week_start, week_end
    )
    return summary


async def _attach_promises(db: AsyncSession, user_id: str, summary: WeeklySummary) -> WeeklySummary:
    """Expose ``promises`` as a view over open commitments (#189), not a column read.

    The weekly report must read the same object the coach tracks, or the two
    promise systems drift the moment one resolves. The attribute is set with
    ``set_committed_value`` so the ORM treats it as loaded, not dirty: the stored
    column is never rewritten by a read, which is what keeps historical weeks
    frozen. Weeks before :data:`PROMISES_VIEW_SINCE` keep their stored JSON.
    """
    if summary.week_start >= PROMISES_VIEW_SINCE:
        commitments = await open_commitments_in_week(
            db,
            user_id,
            summary.week_start,
            summary.week_start + timedelta(days=6),
        )
        view = [
            {
                "text": commitment.what,
                "source_date": (commitment.due_at or commitment.check_back_at).isoformat(),
            }
            for commitment in commitments
        ]
    else:
        view = list(summary.promises or [])
    set_committed_value(summary, "promises", view)
    return summary


async def _attach_reads(db: AsyncSession, user_id: str, summary: WeeklySummary) -> WeeklySummary:
    """Attach every live read the response carries (wellbeing, promises)."""
    await _attach_wellbeing(db, user_id, summary)
    await _attach_promises(db, user_id, summary)
    return summary


async def get_by_week(db: AsyncSession, user_id: str, week_start: date) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary).where(
            WeeklySummary.user_id == user_id,
            WeeklySummary.week_start == week_start,
        )
    )
    summary = result.scalar_one_or_none()
    if summary is not None:
        await _attach_reads(db, user_id, summary)
    return summary


async def get_latest(db: AsyncSession, user_id: str) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    summary = result.scalar_one_or_none()
    if summary is not None:
        await _attach_reads(db, user_id, summary)
    return summary


async def list_history(db: AsyncSession, user_id: str) -> list[WeeklySummary]:
    rows = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(3)
    )
    return list(rows.scalars())


async def generate_if_missing(
    db: AsyncSession,
    user_id: str,
    week_start: date,
    *,
    llm: LLMClient | None = None,
) -> tuple[WeeklySummary, bool]:
    if existing := await get_by_week(db, user_id, week_start):
        return existing, False
    return await generate(db, user_id, week_start, llm=llm), True


async def generate(
    db: AsyncSession,
    user_id: str,
    week_start: date,
    *,
    llm: LLMClient | None = None,
) -> WeeklySummary:
    logger.info("Generating weekly summary week=%s user=%s", week_start, user_id)
    week_end = week_start + timedelta(days=6)

    user_settings = await get_or_create(db, user_id)
    push_level = user_settings.push_level

    entries_result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= week_start,
            InputSource.date <= week_end,
        )
        .order_by(InputSource.date)
    )
    entries = list(entries_result.scalars().all())
    journal_entries = [{"date": str(e.date), "text": e.content} for e in entries]

    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why}
        for g in goals_result.scalars().all()
    ]

    progress_result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.date >= week_start,
            GoalProgress.date <= week_end,
        )
        .order_by(GoalProgress.date)
    )
    progress_entries = list(progress_result.scalars().all())
    goal_progress = [
        {"goal_id": p.goal_id, "note": p.note, "sentiment": p.sentiment, "date": str(p.date)}
        for p in progress_entries
    ]

    from app.core.auth.service import get_user_by_id

    user = await get_user_by_id(db, user_id)
    user_name = user.name if user else "there"

    wellbeing_week = await _compute_wellbeing_week(db, user_id, week_start, week_end)
    domain_summaries: dict = {"goal_progress": goal_progress}
    if wellbeing_week is not None:
        domain_summaries["wellbeing"] = wellbeing_week

    client = llm or get_llm_client()
    system, user_msg = weekly_summary_prompt(
        user_name, push_level, journal_entries, domain_summaries, goals
    )
    result = await client.complete(
        user_msg, response_model=WeeklySummaryResult, system_prompt=system
    )

    await log_llm_call(
        db,
        user_id,
        "weekly_summary",
        f"week of {week_start}",
        result.model_dump(),
        settings.llm_model,
    )
    logger.info("Weekly summary generated week=%s user=%s", week_start, user_id)

    existing = await get_by_week(db, user_id, week_start)
    if existing:
        logger.info("Weekly summary updated (existing) week=%s", week_start)
        existing.narrative = result.narrative
        existing.patterns = result.patterns
        existing.wins = result.wins
        # ``promises`` is no longer prompt output (#189): the column is frozen
        # history for weeks before the view, so a regeneration must not wipe it.
        existing.reflection_question = result.reflection_question
        existing.push_level_used = push_level
        await db.flush()
        await db.refresh(existing)
        existing.wellbeing_week = wellbeing_week
        write_effect(EffectResource.journal)
        return await _attach_reads(db, user_id, existing)

    summary = WeeklySummary(
        user_id=user_id,
        week_start=week_start,
        narrative=result.narrative,
        patterns=result.patterns,
        wins=result.wins,
        reflection_question=result.reflection_question,
        push_level_used=push_level,
    )
    db.add(summary)
    await db.flush()
    summary.wellbeing_week = wellbeing_week
    write_effect(EffectResource.journal)
    return await _attach_reads(db, user_id, summary)
