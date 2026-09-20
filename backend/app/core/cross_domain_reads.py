"""One explicit seam for cross-domain reads.

Consumers depend on this module instead of importing another domain directly.
It depends only on leaf domain models and pure helpers, never on a domain
service that could import it back, so the domain import graph stays acyclic.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.calories import estimate_calories
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.schemas import FitnessCreate, WeightLogCreate
from app.domains.fitness.weight_models import WeightLog
from app.domains.fitness.weight_service import upsert_weight
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.suggestions.models import Suggestion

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


async def has_committed_block(db: AsyncSession, user_id: str, task_id: str) -> bool:
    """Return True when the task has a future planned slot (D-17)."""
    stmt = (
        select(TimeBlock.id)
        .join(time_block_tasks)
        .where(
            TimeBlock.user_id == user_id,
            time_block_tasks.c.task_id == task_id,
            TimeBlock.status == "planned",
            TimeBlock.ends_at >= datetime.now(UTC),
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.first() is not None


__all__ = [
    "ANDROID_APP_LABELS",
    "YOUTUBE_ANDROID",
    "YOUTUBE_WEB",
    "FitnessCreate",
    "PhysicalFitnessLog",
    "Suggestion",
    "WeightLog",
    "WeightLogCreate",
    "estimate_calories",
    "has_committed_block",
    "source_label",
    "upsert_weight",
]
