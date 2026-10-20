"""The weekly summary's promises are a view over commitments (#189).

One source of truth: a current week's ``promises`` reads the open commitments
that belong to it, while a week that predates the view keeps its frozen JSON.
These tests pin both halves and the prompt that no longer asks for promises.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.ai.prompts import weekly_summary_prompt
from app.core.time import today as user_today
from app.core.time import week_span
from app.domains.coaching import commitments as commitments_service
from app.domains.weekly_summaries.models import WeeklySummary
from app.domains.weekly_summaries.schemas import WeeklySummaryResponse
from app.domains.weekly_summaries.service import PROMISES_VIEW_SINCE, get_by_week


def _week_start(today: date) -> date:
    return week_span(today)[0] - timedelta(days=7)


def _summary(user_id: str, week_start: date, promises: list[dict]) -> WeeklySummary:
    return WeeklySummary(
        user_id=user_id,
        week_start=week_start,
        narrative="A week.",
        patterns=[],
        wins=[],
        promises=promises,
        reflection_question="What next?",
        push_level_used=1,
    )


@pytest.mark.asyncio
async def test_current_week_reads_only_open_commitments_in_the_week(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _week_start(today)
    assert week_start >= PROMISES_VIEW_SINCE
    week_end = week_start + timedelta(days=6)

    stale = [{"text": "Frozen old promise", "source_date": "2026-01-01"}]
    db.add(_summary(sample_user.id, week_start, stale))
    await db.flush()

    kept = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Run twice this week",
        due_at=week_start + timedelta(days=1),
        today=today,
    )
    open_no_due = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Call the dentist",
        check_back_at=week_start + timedelta(days=2),
        today=today,
    )
    resolved = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Already done",
        due_at=week_start + timedelta(days=3),
        today=today,
    )
    await commitments_service.resolve_commitment(db, sample_user.id, resolved.id, status="kept")
    await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Next week's promise",
        due_at=week_end + timedelta(days=3),
        today=today,
    )

    summary = await get_by_week(db, sample_user.id, week_start)

    assert summary is not None
    assert summary.promises == [
        {
            "text": "Run twice this week",
            "source_date": (week_start + timedelta(days=1)).isoformat(),
        },
        {"text": "Call the dentist", "source_date": (week_start + timedelta(days=2)).isoformat()},
    ]
    payload = WeeklySummaryResponse.model_validate(summary).model_dump()
    assert [promise["text"] for promise in payload["promises"]] == [
        "Run twice this week",
        "Call the dentist",
    ]
    # Reopening the row in a fresh read still shows the stored column, proving
    # the view never rewrote history.
    stored = (
        await db.execute(select(WeeklySummary.promises).where(WeeklySummary.id == summary.id))
    ).scalar_one()
    assert stored == stale
    assert kept.id != open_no_due.id


@pytest.mark.asyncio
async def test_a_historical_week_keeps_its_frozen_json(db, sample_user):
    old_week = date(2024, 1, 1)
    assert old_week < PROMISES_VIEW_SINCE
    frozen = [{"text": "Bed by 11", "source_date": "2024-01-02"}]
    db.add(_summary(sample_user.id, old_week, frozen))
    await db.flush()

    await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="A promise made today",
        due_at=old_week + timedelta(days=2),
        today=old_week,
    )

    summary = await get_by_week(db, sample_user.id, old_week)

    assert summary is not None
    assert summary.promises == frozen


def test_the_weekly_prompt_no_longer_asks_for_promises():
    system, user = weekly_summary_prompt("A", 3, [], {}, [])

    assert "promises:" not in system
    assert "`promises`" not in system
    assert "future self-commitments" not in system
    assert "Do not extract promises" in system
    assert "promises" not in user


def test_old_model_output_still_parses():
    from app.ai.schemas import WeeklySummaryResult

    result = WeeklySummaryResult.model_validate(
        {
            "narrative": "A week.",
            "patterns": [],
            "wins": [],
            "promises": [{"text": "old output", "source_date": "2026-01-01"}],
            "reflection_question": "What next?",
        }
    )

    assert result.narrative == "A week."
