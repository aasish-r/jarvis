"""One explicit seam for cross-domain reads.

Consumers depend on this module instead of importing another domain directly.
It depends only on leaf domain models and pure helpers, never on a domain
service that could import it back, so the domain import graph stays acyclic.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.calories import estimate_calories
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.schemas import FitnessCreate, WeightLogCreate
from app.domains.fitness.weight_models import WeightLog
from app.domains.fitness.weight_service import upsert_weight
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

# The task statuses that still owe the owner work. A resolved task (done,
# skipped) is history and never reserves Planned cost in Available.
OPEN_TASK_STATUSES = ("pending_review", "confirmed", "scheduled", "in_progress")


ANDROID_APP_LABELS = {
    "com.instagram.android": "Instagram",
    "com.twitter.android": "X",
    "com.reddit.frontpage": "Reddit",
    "com.zhiliaoapp.musically": "TikTok",
    "com.facebook.katana": "Facebook",
    "org.telegram.messenger": "Telegram",
    "com.snapchat.android": "Snapchat",
    "com.whatsapp": "WhatsApp",
    "com.google.android.youtube": "YouTube",
    "com.netflix.mediaclient": "Netflix",
    "com.spotify.music": "Spotify",
    "com.google.android.apps.magazines": "Google News",
    "flipboard.app": "Flipboard",
    "com.linkedin.android": "LinkedIn",
    "com.slack": "Slack",
}

YOUTUBE_WEB = "youtube.com"
YOUTUBE_ANDROID = "com.google.android.youtube"


def source_label(item: dict) -> str:
    domain = item.get("domain")
    if domain:
        if str(domain).lower() == YOUTUBE_WEB:
            return "YouTube"
        return str(domain)
    package = item.get("app_package") or ""
    if package.lower() == YOUTUBE_ANDROID:
        return "YouTube"
    if package in ANDROID_APP_LABELS:
        return ANDROID_APP_LABELS[package]
    friendly = package.rsplit(".", 1)[-1].replace("_", " ").strip()
    return friendly.title() if friendly else "Unknown app"


# --- Task reads for Money (ADR-0020, ADR-0054) --------------------------------
#
# Finance owns Planned cost and reads tasks only to answer two questions: "does
# this task exist and belong to the owner?" and "which open, dated tasks could
# reserve money before the payday window ends?". Both are leaf model reads, so
# they live here instead of finance importing the tasks domain directly.


async def get_owned_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    """One non-deleted task owned by the user, or None."""
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.id == task_id,
            Task.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def find_owned_tasks_by_title(
    db: AsyncSession, user_id: str, title: str, *, limit: int = 10
) -> list[Task]:
    """Non-deleted tasks whose title matches exactly (case-insensitive)."""
    needle = title.strip().lower()
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            func.lower(Task.title) == needle,
        )
        .order_by(Task.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def open_tasks_dated_through(db: AsyncSession, user_id: str, day: date) -> list[Task]:
    """Open tasks whose scheduled or due date is not in the future.

    This is the only task read Available needs: a Planned cost reserves money
    when the task is still open and carries a date at or before the window end.
    Undated intentions are not commitments, so they are deliberately excluded.
    """
    dated = or_(
        and_(Task.scheduled_date.is_not(None), Task.scheduled_date <= day),
        and_(Task.due_date.is_not(None), Task.due_date <= day),
    )
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status.in_(OPEN_TASK_STATUSES),
            dated,
        )
    )
    return list(result.scalars().all())


__all__ = [
    "ANDROID_APP_LABELS",
    "OPEN_TASK_STATUSES",
    "YOUTUBE_ANDROID",
    "YOUTUBE_WEB",
    "FitnessCreate",
    "PhysicalFitnessLog",
    "Suggestion",
    "Task",
    "WeightLog",
    "WeightLogCreate",
    "estimate_calories",
    "find_owned_tasks_by_title",
    "get_owned_task",
    "open_tasks_dated_through",
    "source_label",
    "upsert_weight",
]
