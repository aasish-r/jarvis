"""Wellbeing-today widget.

Reads through the ``wellbeing.service.summary()`` boundary — never imports
``wellbeing.models``. Returns a 24-element ``by_hour`` array of active_seconds
indexed by the user-local hour (ADR-0008: stored times are UTC, read buckets
are local), defaulting missing hours to 0. The frontend renders a sparkline +
top-3 chips.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.domains.wellbeing.service import summary as compute_summary

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    today_d = await today(db, user_id)
    s = await compute_summary(db, user_id, today_d, today_d)

    # Flatten by_hour from list[{hour, active_seconds}] to a 24-element list of seconds.
    by_hour_raw = s.get("by_hour", []) or []
    by_hour: list[int] = [0] * 24
    for entry in by_hour_raw:
        h = entry.get("hour")
        if isinstance(h, int) and 0 <= h < 24:
            by_hour[h] = int(entry.get("active_seconds") or 0)

    by_domain = s.get("by_domain", []) or []
    top_domains = [
        {
            "domain": d["domain"],
            "category": d.get("category", "other"),
            "active_seconds": int(d.get("active_seconds") or 0),
        }
        for d in by_domain[:3]
    ]

    totals = s.get("totals", {}) or {}
    active_seconds = int(totals.get("active_seconds") or 0)
    opens = int(totals.get("opens") or 0)

    logger.debug(
        "Computing wellbeing_today widget user=%s active_seconds=%d top=%d",
        user_id,
        active_seconds,
        len(top_domains),
    )

    return {
        "active_seconds": active_seconds,
        "opens": opens,
        "top_domains": top_domains,
        "by_hour": by_hour,
        "has_data": active_seconds > 0,
    }
