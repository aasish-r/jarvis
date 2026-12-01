"""Orchestration for the coach-owned daily summary (#185) and its digest (#186).

Neither domain may import the other: ``daily_reflections`` owns the row and
``coaching`` owns the observations, while this AI-layer module is allowed to
know both. The scheduler and any future route call here, not into the domains
directly, so the boundary stays one-way.

The daily summary remains the 22:00-local surface. Its trigger first assembles
the digest (which persists answerable items), then generates the summary with a
frozen snapshot of those items. A summary that already exists is never
regenerated; the digest endpoint can still read or build the day's items.

Between the two, the evening rule check (#552, ``ai/rule_check.py``) checks the
day against the owner's Planning rules and adds at most one journal prompt about
a broken rule. It runs only while the day's summary is missing, so a re-run of
the job makes no second model call and adds no second prompt.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LLMClient
from app.ai.rule_check import check_rules
from app.domains.coaching.digest import (
    CoachingDigestItem,
    accept_prompt,
    add_rule_prompt,
    build_digest,
    coach_digest,
    digest_item_payload,
    prompt_question,
    rule_prompt_for_day,
)
from app.domains.daily_reflections.models import DailyReflection
from app.domains.daily_reflections.service import generate_if_missing, get_by_day
from app.domains.journal.asked_lines import format_asked_line


async def generate_digest_for_user(
    db: AsyncSession, user_id: str, local_date: date
) -> list[CoachingDigestItem]:
    """Assemble the day's digest without generating the narrative."""
    return await build_digest(db, user_id, today=local_date)


async def generate_daily_with_digest(
    db: AsyncSession,
    user_id: str,
    local_date: date,
    user_name: str,
    *,
    llm: LLMClient | None = None,
) -> DailyReflection:
    """Build the digest, then generate the daily summary that includes it.

    The summary prompt receives the digest exactly as ``GET /api/coaching/digest``
    returns it: the coach items only (``coach_digest``), each as
    ``digest_item_payload``. So the narrative and the answerable list cannot
    drift apart. Journal prompts are not in it: a tapped prompt already sits in
    the entry as a "Jarvis asked" line, which the reflection prompt reads as
    Jarvis's question. Building is idempotent, which keeps the scheduler safe to
    re-run.

    Before the summary is written, the rule check may add one broken-rule prompt
    (``raise_rule_prompt``); the summary then narrates it with the other items.
    """
    items = await build_digest(db, user_id, today=local_date)
    summary_missing = await get_by_day(db, user_id, local_date) is None
    if summary_missing and await raise_rule_prompt(db, user_id, local_date, llm=llm):
        items = await build_digest(db, user_id, today=local_date)
    items = coach_digest(items)
    payload = [digest_item_payload(item) for item in items]
    return await generate_if_missing(
        db,
        user_id,
        local_date,
        user_name,
        digest_items=payload,
        llm=llm,
    )


async def raise_rule_prompt(
    db: AsyncSession,
    user_id: str,
    local_date: date,
    *,
    llm: LLMClient | None = None,
) -> CoachingDigestItem | None:
    """Check today against the Planning rules and raise at most one journal prompt.

    A day that already holds its rule prompt makes no call. Otherwise one model
    call (none when no rule applies today); a day every rule held raises nothing.
    """
    if existing := await rule_prompt_for_day(db, user_id, local_date):
        return existing
    broken = await check_rules(db, user_id, local_date, llm=llm)
    if broken is None:
        return None
    return await add_rule_prompt(
        db,
        user_id,
        local_date,
        memory_id=broken.memory_id,
        statement=broken.statement,
        question=broken.question,
    )


async def accept_prompt_line(db: AsyncSession, user_id: str, item_id: str) -> str:
    """Accept one journal prompt and return the "Jarvis asked" line to write (#549)."""
    item = await accept_prompt(db, user_id, item_id)
    return format_asked_line(prompt_question(item))


__all__ = [
    "accept_prompt_line",
    "generate_daily_with_digest",
    "generate_digest_for_user",
    "raise_rule_prompt",
]
