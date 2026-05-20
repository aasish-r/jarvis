"""V2-M4: ingest perf benchmark.

If this test passes, V1's synchronous rollup recompute is fast enough on local
SQLite for realistic batch sizes; we keep ingest synchronous and revisit only
when production telemetry says otherwise.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest

from app.domains.wellbeing.ingest import ingest_events
from app.domains.wellbeing.models import WellbeingDevice, WellbeingTrackedDomain
from app.domains.wellbeing.rollups import recompute_rollups_for_dates
from app.domains.wellbeing.schemas import IngestEvent


@pytest.mark.asyncio
async def test_ingest_100_events_under_200ms(db, sample_user):
    """Ingest 100 events spanning 7 days; full ingest + rollup must finish < 200 ms."""
    device = WellbeingDevice(user_id=sample_user.id, name="Lap", token_hash="HASH")
    db.add(device)
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id,
            domain="x.com",
            category="social",
            enabled=True,
            capture_titles=True,
        )
    )
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id,
            domain="reddit.com",
            category="social",
            enabled=True,
            capture_titles=True,
        )
    )
    await db.flush()

    base = datetime(2026, 5, 14, 9, 0, 0, tzinfo=UTC)
    events: list[IngestEvent] = []
    for i in range(100):
        # Spread across 7 days; alternate domains; alternate focus/blur to make
        # rollup pairing meaningful.
        day_offset = i % 7
        is_focus = i % 2 == 0
        domain = "x.com" if i % 3 != 0 else "reddit.com"
        events.append(
            IngestEvent(
                event_type="tab_focused" if is_focus else "tab_blurred",
                domain=domain,
                title=f"Title {i}",
                occurred_at=base + timedelta(days=day_offset, seconds=i * 30),
            )
        )

    start = time.perf_counter()
    counts, dates_touched = await ingest_events(db, device, events)
    if dates_touched:
        await recompute_rollups_for_dates(db, sample_user.id, dates_touched)
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert counts["accepted"] == 100
    print(f"\n[perf] 100-event ingest+rollup: {elapsed_ms:.1f} ms (7 dates touched)")
    assert elapsed_ms < 200, (
        f"Ingest+rollup took {elapsed_ms:.1f} ms for 100 events — "
        "V2-M4 budget is 200 ms; if this regresses, defer to V4 async."
    )
