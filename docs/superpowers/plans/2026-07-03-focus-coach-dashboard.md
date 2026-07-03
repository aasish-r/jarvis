# Focus Coach Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Fitness→Mental tab's single-day `MentalFocusDashboard` with a coach-first `FocusCoachDashboard` backed by a new `GET /api/mental/focus-coach?weeks=2` endpoint that returns rule-based suggestions, a two-week trend band, and a collapsible today drill-in.

**Architecture:** Add a deterministic signal layer (`coach_signals.py`, mirroring `compute_insights`) and an LLM prose layer (`FocusCoachComposer`, mirroring `GoalNudgeComposer` with string fallback) under the existing `mental` domain. The endpoint assembles suggestions + trend (per-day loop reusing `get_focus_dashboard`, plus a `wellbeing.summary` call and a `TimeBlock` follow-through GROUP BY) + today (reusing `get_focus_dashboard` enriched with Piece 2 status/feedback). The browser stays thin: one TanStack Query hook renders three stacked warm-card sections.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

---

> **CRITICAL DEPENDENCY — Piece 2 must ship first.**
> This plan consumes `SessionFeedback` (with `focus_rating`, `work_rating`, `note`, `block_id`) and `TimeBlock.status` values `done`/`missed`, both introduced by Piece 2. **Task 1 is a hard prerequisite gate.** If Task 1 fails, stop — do not proceed.

---

## File Structure

- Create: `backend/app/domains/mental/coach_signals.py` (4 rule-based signal detectors, mirroring `compute_insights`)
- Create: `backend/app/ai/focus_coach_composer.py` (`FocusCoachComposer` LLM prose layer, mirroring `GoalNudgeComposer`)
- Create: `backend/app/domains/mental/coach_service.py` (trend aggregation + endpoint assembly `get_focus_coach`)
- Modify: `backend/app/domains/mental/schemas.py` (add `FocusCoachResponse` and sub-schemas)
- Modify: `backend/app/domains/mental/router.py` (add `GET /api/mental/focus-coach`)
- Create: `backend/tests/domains/test_focus_coach.py` (signals + trend + endpoint)
- Create: `backend/tests/ai/test_focus_coach_composer.py` (composer unit tests, mirroring `test_goal_nudge_composer.py`)
- Create: `frontend/src/api/focusCoach.ts`
- Create: `frontend/src/hooks/useFocusCoach.ts`
- Create: `frontend/src/components/FocusCoachDashboard.tsx`
- Modify: `frontend/src/types/api.ts` (add `FocusCoachResponse` and sub-types)
- Modify: `frontend/src/pages/Fitness.tsx` (swap `MentalFocusDashboard` render for `FocusCoachDashboard`)
- Create: `frontend/src/__tests__/components/FocusCoachDashboard.test.tsx`

**No changes** to `backend/app/main.py` (`mental_router` already registered), `conftest.py` (already imports planner models), `MentalFocusDashboard.tsx`, or `useMentalFocusDashboard.ts` (kept — progress calendar and `get_focus_dashboard` still consume them).

---

### Task 1: Prerequisites — Verify Piece 2 Schema Exists

**Files:**
- Test: `backend/tests/domains/test_focus_coach.py`

- [ ] **Step 1: Write the prerequisite smoke test**

Create `backend/tests/domains/test_focus_coach.py`:

```python
from datetime import date

import pytest
from sqlalchemy import inspect

from app.domains.planner.models import TimeBlock


def test_piece2_session_feedback_model_present():
    """Piece 2 hard dependency: SessionFeedback with focus/work ratings must exist."""
    from app.domains.planner.models import SessionFeedback  # noqa: F401

    columns = {c["name"] for c in inspect(SessionFeedback).columns}
    assert "focus_rating" in columns, (
        "Piece 2 not detected: SessionFeedback.focus_rating missing. "
        "Build Piece 2 before this plan."
    )
    assert "work_rating" in columns
    assert "time_block_id" in columns


def test_piece2_timeblock_status_supports_done_missed():
    """TimeBlock.status must accept done/missed."""
    block = TimeBlock(
        user_id="x",
        title="t",
        block_type="focus",
        source="manual",
        starts_at="2026-07-03T09:00:00",
        ends_at="2026-07-03T10:00:00",
        status="done",
    )
    assert block.status == "done"
```

- [ ] **Step 2: Run the smoke test**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py::test_piece2_session_feedback_model_present tests/domains/test_focus_coach.py::test_piece2_timeblock_status_supports_done_missed -v
```

If it fails with `ImportError: cannot import name 'SessionFeedback'` — **STOP. Build Piece 2 first.**

- [ ] **Step 3: Commit the test scaffold**

```bash
git add backend/tests/domains/test_focus_coach.py
git commit -m "test: add Piece 2 prerequisite gate for focus coach"
```

---

### Task 2: Backend Rule-Based Signal Detectors (`coach_signals.py`)

**Files:**
- Create: `backend/app/domains/mental/coach_signals.py`
- Test: `backend/tests/domains/test_focus_coach.py` (append)

**Interfaces:**
- Mirrors `compute_insights`: pure async functions, no LLM, computed on-demand.
- Each detector returns a `FocusSignal` or `None`.
- v1 signals: `time_of_day_quality`, `top_rupture_source`, `reliable_category`, `follow_through_drop`.
- Min-session thresholds prevent firing with too little data.

- [ ] **Step 1: Write the failing signal tests**

Append to `backend/tests/domains/test_focus_coach.py`:

```python
from datetime import UTC, datetime, timedelta

from app.domains.mental.coach_signals import (
    detect_follow_through_drop,
    detect_reliable_category,
    detect_time_of_day_quality,
    detect_top_rupture_source,
)
from app.domains.planner.models import SessionFeedback, TimeBlock


def _block_kwargs(day: date, hour: int, **overrides) -> dict:
    start = datetime.combine(day, datetime.min.time(), tzinfo=UTC).replace(hour=hour)
    base = dict(
        user_id="u",
        title="focus",
        block_type="focus",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(hours=1),
        status="done",
    )
    base.update(overrides)
    return base


async def _seed_feedback(db, user_id, block, focus_rating, work_rating=4):
    db.add(
        SessionFeedback(
            user_id=user_id,
            time_block_id=block.id,
            focus_rating=focus_rating,
            work_rating=work_rating,
            note="",
        )
    )
    await db.flush()


async def test_time_of_day_quality_fires_when_morning_beats_afternoon(db, sample_user):
    day = date(2026, 6, 20)
    for i in range(4):
        m = TimeBlock(**_block_kwargs(day, 9 + i, user_id=sample_user.id, status="done"))
        a = TimeBlock(**_block_kwargs(day, 14 + i, user_id=sample_user.id, status="done"))
        db.add_all([m, a])
        await db.flush()
        await _seed_feedback(db, sample_user.id, m, 5)
        await _seed_feedback(db, sample_user.id, a, 2)
    sig = await detect_time_of_day_quality(db, sample_user.id, day - timedelta(days=6), day)
    assert sig is not None
    assert sig.kind == "time_of_day_quality"
    assert "focus_rating by time-of-day" in sig.evidence


async def test_time_of_day_quality_returns_none_with_too_few_sessions(db, sample_user):
    day = date(2026, 6, 20)
    m = TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id))
    db.add(m)
    await db.flush()
    await _seed_feedback(db, sample_user.id, m, 5)
    assert await detect_time_of_day_quality(db, sample_user.id, day, day) is None


async def test_reliable_category_fires_for_high_done_rate(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(5):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done", effort_category="exercise")))
    await db.flush()
    sig = await detect_reliable_category(db, sample_user.id, day, day)
    assert sig is not None
    assert sig.kind == "reliable_category"
    assert sig.comparison["category"] == "exercise"


async def test_reliable_category_returns_none_under_min_sessions(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(2):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done", effort_category="exercise")))
    await db.flush()
    assert await detect_reliable_category(db, sample_user.id, day, day) is None


async def test_follow_through_drop_fires_when_rate_drops_15pts(db, sample_user):
    this_week = date(2026, 6, 27)
    last_week = date(2026, 6, 20)
    for _ in range(8):
        db.add(TimeBlock(**_block_kwargs(last_week, 9, user_id=sample_user.id, status="done")))
    for _ in range(2):
        db.add(TimeBlock(**_block_kwargs(last_week, 10, user_id=sample_user.id, status="missed")))
    for _ in range(4):
        db.add(TimeBlock(**_block_kwargs(this_week, 9, user_id=sample_user.id, status="done")))
    for _ in range(6):
        db.add(TimeBlock(**_block_kwargs(this_week, 10, user_id=sample_user.id, status="missed")))
    await db.flush()
    sig = await detect_follow_through_drop(db, sample_user.id, this_week - timedelta(days=6), this_week)
    assert sig is not None
    assert sig.kind == "follow_through_drop"


async def test_follow_through_drop_returns_none_when_stable(db, sample_user):
    day = date(2026, 6, 27)
    for _ in range(5):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done")))
    await db.flush()
    assert await detect_follow_through_drop(db, sample_user.id, day - timedelta(days=6), day) is None


async def test_top_rupture_source_returns_none_below_threshold(db, sample_user):
    day = date(2026, 6, 20)
    assert await detect_top_rupture_source(db, sample_user.id, day, day) is None
```

- [ ] **Step 2: Run to confirm module does not exist**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -v
```

Expected: `ImportError`.

- [ ] **Step 3: Add the `FocusSignal` schema**

Add to `backend/app/domains/mental/schemas.py`:

```python
class FocusSignal(BaseModel):
    kind: str
    headline: str
    body: str
    evidence: str
    comparison: dict = {}
```

- [ ] **Step 4: Implement the signal layer**

Create `backend/app/domains/mental/coach_signals.py`:

```python
"""Rule-based focus-coach signals.

Mirrors app/ai/insights.py: pure async functions over the data, no LLM, computed
on-demand. Each detector returns a FocusSignal or None. No signal fires without
enough data.
"""

import logging
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.schemas import FocusSignal
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.wellbeing.service import summary as wellbeing_summary

logger = logging.getLogger(__name__)

FOCUS_BLOCK_TYPES = {"focus", "task"}

TIME_OF_DAY_MIN_PER_BUCKET = 3
TIME_OF_DAY_MIN_GAP = 1.0
RELIABLE_CATEGORY_MIN_SESSIONS = 5
RUPTURE_MIN_OPENS_PER_WEEK = 20
FOLLOW_THROUGH_DROP_PTS = 0.15


def _bucket_for_hour(hour: int) -> str:
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    return "evening"


async def detect_time_of_day_quality(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    """The 'schedule deep work before noon' signal."""
    rows = await db.execute(
        select(SessionFeedback.focus_rating, TimeBlock.starts_at).join(
            TimeBlock, TimeBlock.id == SessionFeedback.time_block_id
        ).where(
            SessionFeedback.user_id == user_id,
            TimeBlock.starts_at >= start,
            TimeBlock.starts_at < end + timedelta(days=1),
            SessionFeedback.focus_rating.is_not(None),
        )
    )
    by_bucket: dict[str, list[int]] = defaultdict(list)
    for rating, starts_at in rows.all():
        by_bucket[_bucket_for_hour(starts_at.hour)].append(rating)

    all_ratings = [r for ratings in by_bucket.values() for r in ratings]
    if len(all_ratings) < TIME_OF_DAY_MIN_PER_BUCKET * 2:
        return None
    overall = sum(all_ratings) / len(all_ratings)

    best_bucket, best_mean, best_gap = None, 0.0, 0.0
    for bucket, ratings in by_bucket.items():
        if len(ratings) < TIME_OF_DAY_MIN_PER_BUCKET:
            continue
        mean = sum(ratings) / len(ratings)
        gap = mean - overall
        if abs(gap) >= abs(best_gap) and abs(gap) >= TIME_OF_DAY_MIN_GAP:
            best_bucket, best_mean, best_gap = bucket, mean, gap

    if best_bucket is None:
        return None
    direction = "sharper" if best_gap > 0 else "heavier"
    return FocusSignal(
        kind="time_of_day_quality",
        headline=f"Your {best_bucket}s are {direction}",
        body=(
            f"Mean focus rating {best_mean:.1f} in the {best_bucket}, vs {overall:.1f} overall. "
            f"{'Protect deep work here.' if best_gap > 0 else 'Consider moving deep work earlier.'}"
        ),
        evidence="focus_rating by time-of-day, last 2 weeks",
        comparison={"best_bucket": best_bucket, "best_mean": best_mean, "overall_mean": overall},
    )


async def detect_reliable_category(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    """The positive 'you follow through on X' signal."""
    rows = await db.execute(
        select(TimeBlock.effort_category, TimeBlock.status).where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
            TimeBlock.starts_at >= start,
            TimeBlock.starts_at < end + timedelta(days=1),
            TimeBlock.status.in_(["done", "missed"]),
            TimeBlock.effort_category.is_not(None),
        )
    )
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"done": 0, "missed": 0})
    for category, status in rows.all():
        totals[category][status] += 1

    best_category, best_rate = None, -1.0
    for category, counts in totals.items():
        total = counts["done"] + counts["missed"]
        if total < RELIABLE_CATEGORY_MIN_SESSIONS:
            continue
        rate = counts["done"] / total
        if rate > best_rate:
            best_category, best_rate = category, rate

    if best_category is None or best_rate < 0.6:
        return None
    return FocusSignal(
        kind="reliable_category",
        headline=f"You follow through on {best_category}",
        body=f"{best_rate * 100:.0f}% done-rate across {totals[best_category]['done'] + totals[best_category]['missed']} {best_category} sessions.",
        evidence="session outcomes by effort_category",
        comparison={"category": best_category, "done_rate": best_rate},
    )


async def detect_top_rupture_source(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    """The 'X keeps pulling you out' signal."""
    blocks_rows = await db.execute(
        select(TimeBlock.starts_at, TimeBlock.ends_at).where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
            TimeBlock.starts_at >= start,
            TimeBlock.starts_at < end + timedelta(days=1),
        )
    )
    focus_blocks = [(s, e) for s, e in blocks_rows.all()]
    if not focus_blocks:
        return None
    wb = await wellbeing_summary(db, user_id, start, end, focus_blocks=focus_blocks)
    by_domain = wb.get("by_domain", [])
    if not by_domain:
        return None
    top = max(by_domain, key=lambda d: int(d.get("opens", 0)))
    opens = int(top.get("opens", 0))
    weeks = max(1, (end - start).days // 7)
    if opens < RUPTURE_MIN_OPENS_PER_WEEK * weeks:
        return None
    label = top.get("domain") or top.get("app_package") or "Unknown"
    return FocusSignal(
        kind="top_rupture_source",
        headline=f"{label} keeps pulling you out",
        body=f"{opens} opens during planned focus blocks this window.",
        evidence="wellbeing events during focus/task blocks",
        comparison={"label": label, "opens": opens},
    )


async def detect_follow_through_drop(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    """Downward signal when this window's follow-through drops >=15pts vs prior."""
    window_days = (end - start).days + 1
    prior_start = start - timedelta(days=window_days)

    async def _rate(lo: date, hi: date) -> float | None:
        rows = await db.execute(
            select(TimeBlock.status).where(
                TimeBlock.user_id == user_id,
                TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
                TimeBlock.starts_at >= lo,
                TimeBlock.starts_at < hi + timedelta(days=1),
                TimeBlock.status.in_(["done", "missed"]),
            )
        )
        done = missed = 0
        for (status,) in rows.all():
            if status == "done":
                done += 1
            else:
                missed += 1
        total = done + missed
        return None if total == 0 else done / total

    current = await _rate(start, end)
    prior = await _rate(prior_start, start - timedelta(days=1))
    if current is None or prior is None:
        return None
    if prior - current < FOLLOW_THROUGH_DROP_PTS:
        return None
    return FocusSignal(
        kind="follow_through_drop",
        headline="Follow-through slipped this window",
        body=f"{current * 100:.0f}% done now vs {prior * 100:.0f}% the prior window.",
        evidence="session outcomes, this week vs last",
        comparison={"current_rate": current, "prior_rate": prior},
    )
```

- [ ] **Step 5: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -v
cd backend && uv run ruff check app/domains/mental/coach_signals.py app/domains/mental/schemas.py && uv run ruff format app/domains/mental/coach_signals.py app/domains/mental/schemas.py
git add backend/app/domains/mental/coach_signals.py backend/app/domains/mental/schemas.py backend/tests/domains/test_focus_coach.py
git commit -m "feat(coach): add rule-based focus coach signal detectors"
```

---

### Task 3: Backend LLM Prose Layer (`FocusCoachComposer`)

**Files:**
- Create: `backend/app/ai/focus_coach_composer.py`
- Test: `backend/tests/ai/test_focus_coach_composer.py`

- [ ] **Step 1: Write the failing composer tests**

Create `backend/tests/ai/test_focus_coach_composer.py`:

```python
import pytest

from app.ai.focus_coach_composer import ComposedSuggestion, FocusCoachComposer
from app.domains.mental.schemas import FocusSignal


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def complete(self, prompt, response_model=None, system_prompt=None):
        self.calls.append({"prompt": prompt, "system": system_prompt})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _signal() -> FocusSignal:
    return FocusSignal(
        kind="time_of_day_quality",
        headline="Your afternoons are heavier",
        body="Mean focus 2.1 in the afternoon vs 4.0 overall.",
        evidence="focus_rating by time-of-day, last 2 weeks",
        comparison={"best_bucket": "morning"},
    )


async def test_composer_returns_composed_headline_body():
    llm = FakeLLM(ComposedSuggestion(headline="Mornings are your edge", body="Move deep work before noon."))
    composer = FocusCoachComposer(llm)
    result = await composer.compose(_signal(), trend_context={"window_weeks": 2})
    assert result.headline == "Mornings are your edge"
    assert "noon" in result.body


async def test_composer_passes_signal_into_prompt():
    llm = FakeLLM(ComposedSuggestion(headline="x", body="y"))
    composer = FocusCoachComposer(llm)
    await composer.compose(_signal(), trend_context={"window_weeks": 2})
    call = llm.calls[0]
    combined = call["system"] + "\n" + call["prompt"]
    assert "afternoons" in combined.lower()
    assert "focus_rating by time-of-day" in combined


async def test_composer_raises_on_llm_failure():
    llm = FakeLLM(RuntimeError("boom"))
    composer = FocusCoachComposer(llm)
    with pytest.raises(RuntimeError):
        await composer.compose(_signal(), trend_context={"window_weeks": 2})
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd backend && uv run pytest tests/ai/test_focus_coach_composer.py -v
```

- [ ] **Step 3: Implement the composer**

Create `backend/app/ai/focus_coach_composer.py`:

```python
"""LLM prose layer for the focus coach. Mirrors app/ai/goal_nudge_composer.py.

The signal detection (coach_signals.py) is deterministic; this composer only
WORDS the insight using WITNESS_FRAMING. It raises on LLM failure — the caller
(coach_service.get_focus_coach) wraps it in a try/except for the string fallback.
"""

import json
import logging

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient
from app.ai.prompts import WITNESS_FRAMING
from app.domains.mental.schemas import FocusSignal

logger = logging.getLogger(__name__)

COMPOSE_SYSTEM = (
    f"{WITNESS_FRAMING}\n\n"
    "You word one focus-coach insight for the user. You are given a deterministic "
    "signal (headline, body, evidence) and a little trend context. Rewrite the "
    "headline and body so they sound warm, specific, and human — never clinical.\n\n"
    "Rules:\n"
    "- Describe effort, not achievement. Never grade. Never shame.\n"
    "- Keep the headline to one short line; the body to 1-2 sentences.\n"
    "- Ground the insight in the evidence, but do NOT parrot the evidence string.\n"
    "- Do not invent numbers that are not in the signal body or trend context.\n\n"
    'Return JSON: {"headline": "<one line>", "body": "<1-2 sentences>"}'
)


class ComposedSuggestion(BaseModel):
    headline: str
    body: str


class FocusCoachComposer:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def compose(
        self, signal: FocusSignal, *, trend_context: dict
    ) -> ComposedSuggestion:
        user_msg = (
            f"signal_kind: {signal.kind}\n"
            f"signal_headline: {signal.headline}\n"
            f"signal_body: {signal.body}\n"
            f"evidence_source: {signal.evidence}\n"
            f"comparison: {json.dumps(signal.comparison, default=str)}\n"
            f"trend_context: {json.dumps(trend_context, default=str)}\n"
        )
        logger.info("Composing focus coach prose kind=%s", signal.kind)
        return await self.llm.complete(
            user_msg,
            response_model=ComposedSuggestion,
            system_prompt=COMPOSE_SYSTEM,
        )
```

- [ ] **Step 4: Run + lint + commit**

```bash
cd backend && uv run pytest tests/ai/test_focus_coach_composer.py -v
cd backend && uv run ruff check app/ai/focus_coach_composer.py && uv run ruff format app/ai/focus_coach_composer.py
git add backend/app/ai/focus_coach_composer.py backend/tests/ai/test_focus_coach_composer.py
git commit -m "feat(coach): add FocusCoachComposer LLM prose layer"
```

---

### Task 4: Backend Trend Aggregation (`coach_service.py` — trends + today)

**Files:**
- Create: `backend/app/domains/mental/coach_service.py`
- Modify: `backend/app/domains/mental/schemas.py` (add trend + today sub-schemas)
- Test: `backend/tests/domains/test_focus_coach.py` (append)

- [ ] **Step 1: Write the failing trend tests**

Append to `backend/tests/domains/test_focus_coach.py`:

```python
from app.domains.mental.coach_service import (
    build_today_drillin,
    compute_follow_through,
    compute_trend,
)


async def test_follow_through_counts_done_missed_and_rate(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(3):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done")))
    db.add(TimeBlock(**_block_kwargs(day, 10, user_id=sample_user.id, status="missed")))
    await db.flush()
    ft = await compute_follow_through(db, sample_user.id, day, day)
    assert ft.done == 3 and ft.missed == 1
    assert ft.rate == 0.75


async def test_follow_through_zero_total_is_zero_rate(db, sample_user):
    day = date(2026, 6, 20)
    ft = await compute_follow_through(db, sample_user.id, day, day)
    assert ft.done == 0 and ft.missed == 0 and ft.rate == 0.0


async def test_trend_loops_per_day_and_flags_below_baseline(db, sample_user):
    start = date(2026, 6, 16)
    end = date(2026, 6, 20)
    d1 = TimeBlock(**_block_kwargs(start, 9, user_id=sample_user.id, status="done"))
    d2 = TimeBlock(**_block_kwargs(end, 9, user_id=sample_user.id, status="done"))
    db.add_all([d1, d2])
    await db.flush()
    await _seed_feedback(db, sample_user.id, d1, 5)
    await _seed_feedback(db, sample_user.id, d2, 1)
    trend = await compute_trend(db, sample_user.id, start, end)
    by_date = {d.day: d for d in trend.days}
    assert by_date[start.isoformat()].focus_quality == 5.0
    assert by_date[end.isoformat()].focus_quality == 1.0
    assert by_date[end.isoformat()].below_baseline is True
    assert by_date[start.isoformat()].below_baseline is False


async def test_today_drillin_reuses_focus_dashboard_and_adds_status_feedback(db, sample_user):
    day = date(2026, 6, 20)
    block = TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done", title="Deep work"))
    db.add(block)
    await db.flush()
    await _seed_feedback(db, sample_user.id, block, 4, work_rating=3)
    today = await build_today_drillin(db, sample_user.id, day)
    assert len(today.sessions) == 1
    s = today.sessions[0]
    assert s.block_id == block.id
    assert s.status == "done"
    assert s.feedback is not None
    assert s.feedback["focus_rating"] == 4
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -k "follow_through or trend or today_drillin" -v
```

- [ ] **Step 3: Add the trend + today sub-schemas**

Add to `backend/app/domains/mental/schemas.py`:

```python
class FocusTrendDay(BaseModel):
    day: str
    focus_quality: float | None = None
    work_quality: float | None = None
    planned_min: int = 0
    focused_min: int = 0
    opens: int = 0
    below_baseline: bool = False


class FocusFollowThrough(BaseModel):
    done: int
    missed: int
    rate: float


class FocusRupture(BaseModel):
    label: str
    opens: int


class FocusPlanVsReality(BaseModel):
    planned_min: int
    focused_min: int
    note: str | None = None


class FocusTrend(BaseModel):
    days: list[FocusTrendDay]
    follow_through: FocusFollowThrough
    top_ruptures: list[FocusRupture]
    plan_vs_reality: FocusPlanVsReality


class FocusCoachTodaySession(BaseModel):
    block_id: str
    title: str
    start: str
    end: str
    status: str | None = None
    feedback: dict | None = None


class FocusCoachToday(BaseModel):
    sessions: list[FocusCoachTodaySession]
```

- [ ] **Step 4: Implement trend aggregation + today drill-in**

Create `backend/app/domains/mental/coach_service.py`. (See subagent's full implementation in the conversation — `compute_follow_through`, `_day_ratings`, `compute_trend`, `build_today_drillin`. Key pattern: loop `get_focus_dashboard` per day mirroring `progress/service.py:262`; single SQL GROUP BY for follow-through; one `wellbeing.summary` call for ruptures + plan_vs_reality.)

The implementer should read `backend/app/domains/mental/service.py:286` (`get_focus_dashboard`) to confirm the exact dict keys returned (`stats.planned_focus_minutes`, `stats.actual_focus_minutes`, `stats.distraction_opens`, `blocks[].id/title/start_time/end_time`) and read `backend/app/domains/wellbeing/service.py` for `_source_label`/`_source_bucket_key` helper names.

- [ ] **Step 5: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -k "follow_through or trend or today_drillin" -v
cd backend && uv run ruff check app/domains/mental/coach_service.py app/domains/mental/schemas.py && uv run ruff format app/domains/mental/coach_service.py app/domains/mental/schemas.py
git add backend/app/domains/mental/coach_service.py backend/app/domains/mental/schemas.py backend/tests/domains/test_focus_coach.py
git commit -m "feat(coach): add trend aggregation and today drill-in"
```

---

### Task 5: Backend Assemble `GET /api/mental/focus-coach` Endpoint

**Files:**
- Modify: `backend/app/domains/mental/coach_service.py` (add `get_focus_coach` with composer fallback)
- Modify: `backend/app/domains/mental/schemas.py` (add `FocusSuggestion`, `FocusCoachResponse`)
- Modify: `backend/app/domains/mental/router.py` (add the route)
- Test: `backend/tests/domains/test_focus_coach.py` (append)

- [ ] **Step 1: Write the failing endpoint tests**

Append to `backend/tests/domains/test_focus_coach.py`:

```python
from unittest.mock import AsyncMock, patch


async def test_focus_coach_endpoint_returns_three_layers_empty_when_no_data(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "empty@e.com", "password": "secret123", "name": "Empty"},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    r = await client.get("/api/mental/focus-coach", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body.keys()) >= {"suggestions", "trend", "today"}
    assert body["suggestions"] == []
    assert "days" in body["trend"]
    assert "sessions" in body["today"]


async def test_focus_coach_endpoint_respects_weeks_param(client):
    res = await client.post(
        "/api/auth/register", json={"email": "w@e.com", "password": "secret123", "name": "W"}
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    r2 = await client.get("/api/mental/focus-coach?weeks=3", headers=headers)
    assert r2.status_code == 200
    assert len(r2.json()["trend"]["days"]) == 21


async def test_focus_coach_fallback_when_llm_fails(client, db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(5):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done", effort_category="exercise")))
    await db.flush()

    from app.core.auth.service import hash_password
    sample_user.email = "fb@e.com"
    sample_user.password_hash = hash_password("secret123")
    await db.flush()
    login = await client.post("/api/auth/login", json={"email": "fb@e.com", "password": "secret123"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    with patch("app.domains.mental.coach_service.FocusCoachComposer") as MockComposer:
        MockComposer.return_value.compose = AsyncMock(side_effect=RuntimeError("llm down"))
        r = await client.get("/api/mental/focus-coach", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["suggestions"]
    assert all("evidence" in s and s["evidence"] for s in body["suggestions"])


async def test_old_focus_dashboard_endpoint_still_works(client):
    res = await client.post(
        "/api/auth/register", json={"email": "old@e.com", "password": "secret123", "name": "Old"}
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    r = await client.get("/api/mental/focus-dashboard?date=2026-07-03", headers=headers)
    assert r.status_code == 200
```

- [ ] **Step 2: Run to confirm endpoint does not exist**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -k "focus_coach_endpoint or old_focus_dashboard" -v
```

- [ ] **Step 3: Add response schemas**

Add to `backend/app/domains/mental/schemas.py`:

```python
class FocusSuggestion(BaseModel):
    kind: str
    headline: str
    body: str
    evidence: str
    composed: bool = False


class FocusCoachResponse(BaseModel):
    suggestions: list[FocusSuggestion]
    trend: FocusTrend
    today: FocusCoachToday
```

- [ ] **Step 4: Implement the assembler with composer fallback**

Add `get_focus_coach` to `coach_service.py`. Mirrors `_compose_or_fallback` at `suggestions/service.py:585` — composer raises, caller catches per-signal. Runs all four detectors, composes prose with string fallback, caps at 3 suggestions, audits via `log_llm_call`. (Full code in subagent output — the implementer should write it to match the schema and the four-signal + fallback pattern.)

- [ ] **Step 5: Add the route**

Add to `backend/app/domains/mental/router.py`:

```python
from fastapi import Query

@router.get("/focus-coach", response_model=FocusCoachResponse)
async def focus_coach_route(
    weeks: int = Query(default=2, ge=1, le=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_focus_coach(db, current_user.id, weeks=weeks)
```

- [ ] **Step 6: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py -v
cd backend && uv run ruff check app/domains/mental/ && uv run ruff format app/domains/mental/
git add backend/app/domains/mental/coach_service.py backend/app/domains/mental/schemas.py backend/app/domains/mental/router.py backend/tests/domains/test_focus_coach.py
git commit -m "feat(coach): assemble GET /api/mental/focus-coach with LLM prose fallback"
```

---

### Task 6: Frontend Types + API + `useFocusCoach` Hook

**Files:**
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/api/focusCoach.ts`
- Create: `frontend/src/hooks/useFocusCoach.ts`

- [ ] **Step 1: Add the types**

Add to `frontend/src/types/api.ts`:

```ts
export interface FocusSuggestion {
  kind: string;
  headline: string;
  body: string;
  evidence: string;
  composed: boolean;
}

export interface FocusTrendDay {
  day: string;
  focus_quality: number | null;
  work_quality: number | null;
  planned_min: number;
  focused_min: number;
  opens: number;
  below_baseline: boolean;
}

export interface FocusFollowThrough {
  done: number;
  missed: number;
  rate: number;
}

export interface FocusRupture {
  label: string;
  opens: number;
}

export interface FocusPlanVsReality {
  planned_min: number;
  focused_min: number;
  note: string | null;
}

export interface FocusTrend {
  days: FocusTrendDay[];
  follow_through: FocusFollowThrough;
  top_ruptures: FocusRupture[];
  plan_vs_reality: FocusPlanVsReality;
}

export interface FocusCoachTodaySession {
  block_id: string;
  title: string;
  start: string;
  end: string;
  status: string | null;
  feedback: { focus_rating: number; work_rating: number; note: string | null } | null;
}

export interface FocusCoachToday {
  sessions: FocusCoachTodaySession[];
}

export interface FocusCoachResponse {
  suggestions: FocusSuggestion[];
  trend: FocusTrend;
  today: FocusCoachToday;
}
```

- [ ] **Step 2: Create the API client**

Create `frontend/src/api/focusCoach.ts`:

```ts
import api from "./client";
import type { FocusCoachResponse } from "../types/api";

export async function getFocusCoach(weeks = 2): Promise<FocusCoachResponse> {
  const res = await api.get<FocusCoachResponse>("/mental/focus-coach", {
    params: { weeks },
  });
  return res.data;
}
```

- [ ] **Step 3: Create the hook**

Create `frontend/src/hooks/useFocusCoach.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { getFocusCoach } from "../api/focusCoach";

export function focusCoachKey(weeks: number) {
  return ["mental", "focus-coach", weeks] as const;
}

export function useFocusCoach(weeks = 2) {
  return useQuery({
    queryKey: focusCoachKey(weeks),
    queryFn: () => getFocusCoach(weeks),
    staleTime: 30_000,
  });
}
```

- [ ] **Step 4: Typecheck + lint + commit**

```bash
cd frontend && npm run typecheck && npm run lint
git add frontend/src/types/api.ts frontend/src/api/focusCoach.ts frontend/src/hooks/useFocusCoach.ts
git commit -m "feat(coach): add focus coach frontend types, API client, and hook"
```

---

### Task 7: Frontend `FocusCoachDashboard` Component

**Files:**
- Create: `frontend/src/components/FocusCoachDashboard.tsx`
- Create: `frontend/src/__tests__/components/FocusCoachDashboard.test.tsx`

- [ ] **Step 1: Write the failing component test**

Create `frontend/src/__tests__/components/FocusCoachDashboard.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { FocusCoachDashboard } from "../../components/FocusCoachDashboard";
import type { FocusCoachResponse } from "../../types/api";

function withClient(node: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{node}</QueryClientProvider>;
}

vi.mock("../../api/focusCoach", () => ({
  getFocusCoach: vi.fn(),
}));

import { getFocusCoach } from "../../api/focusCoach";

const full: FocusCoachResponse = {
  suggestions: [
    {
      kind: "time_of_day_quality",
      headline: "Your mornings are sharper",
      body: "Mean focus 4.5 in the morning vs 2.9 overall. Protect deep work here.",
      evidence: "focus_rating by time-of-day, last 2 weeks",
      composed: true,
    },
  ],
  trend: {
    days: [
      { day: "2026-06-20", focus_quality: 4.5, work_quality: 4, planned_min: 120, focused_min: 110, opens: 3, below_baseline: false },
      { day: "2026-06-21", focus_quality: 2.0, work_quality: 3, planned_min: 120, focused_min: 40, opens: 12, below_baseline: true },
    ],
    follow_through: { done: 8, missed: 2, rate: 0.8 },
    top_ruptures: [{ label: "youtube.com", opens: 34 }],
    plan_vs_reality: { planned_min: 240, focused_min: 150, note: "below your baseline" },
  },
  today: {
    sessions: [
      {
        block_id: "b1",
        title: "Deep work",
        start: "09:00",
        end: "10:00",
        status: "done",
        feedback: { focus_rating: 4, work_rating: 4, note: "in the zone" },
      },
    ],
  },
};

beforeEach(() => vi.clearAllMocks());

describe("FocusCoachDashboard", () => {
  it("renders the suggestion headline and its evidence citation", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText("Your mornings are sharper")).toBeTruthy();
    expect(screen.getByText(/focus_rating by time-of-day/)).toBeTruthy();
  });

  it("marks below-baseline trend days distinctly", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    const bad = await screen.findByTestId("trend-day-2026-06-21");
    expect(bad.className).toContain("below-baseline");
  });

  it("renders the follow-through rate", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText(/8 done/)).toBeTruthy();
    expect(screen.getByText(/80%/)).toBeTruthy();
  });

  it("expands the today drill-in to show session status and feedback", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(screen.queryByText("in the zone")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /today/i }));
    expect(await screen.findByText("in the zone")).toBeTruthy();
  });

  it("renders an empty suggestions layer without fabricating", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue({ ...full, suggestions: [] });
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText(/no suggestions yet/i)).toBeTruthy();
  });
});
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd frontend && npm run test -- --run src/__tests__/components/FocusCoachDashboard.test.tsx
```

- [ ] **Step 3: Implement the component**

Create `frontend/src/components/FocusCoachDashboard.tsx` — three stacked warm-card sections: ① Coach (up to 3 suggestions with evidence citations), ② Trend band (sparkline, follow-through %, ruptures, plan-vs-reality), ③ Today drill-in (collapsed). Reuse the card classes from `MentalFocusDashboard.tsx` (`rounded-2xl border-border-subtle bg-bg-card`, serif headings, uppercase tracking labels). The sparkline is a CSS bar chart (no chart lib). Full component code is in the subagent output above.

- [ ] **Step 4: Run + lint + commit**

```bash
cd frontend && npm run test -- --run src/__tests__/components/FocusCoachDashboard.test.tsx
cd frontend && npm run typecheck && npm run lint
git add frontend/src/components/FocusCoachDashboard.tsx frontend/src/__tests__/components/FocusCoachDashboard.test.tsx
git commit -m "feat(coach): add FocusCoachDashboard component with trend band and today drill-in"
```

---

### Task 8: Wire Into `Fitness.tsx`, Replace `MentalFocusDashboard` Render

**Files:**
- Modify: `frontend/src/pages/Fitness.tsx`

- [ ] **Step 1: Swap the import and render**

In `frontend/src/pages/Fitness.tsx`:

1. Add the import:
```tsx
import { FocusCoachDashboard } from "../components/FocusCoachDashboard";
```
2. Replace `<MentalFocusDashboard date={today} />` (line ~82) with `<FocusCoachDashboard />`. The branch becomes:
```tsx
  if (tab === "mental") {
    return (
      <div className="px-6 py-8 max-w-3xl">
        <FitnessHeader tab="mental" onTabChange={onTabChange} />
        <FocusCoachDashboard />
      </div>
    );
  }
```

Do **NOT** delete `MentalFocusDashboard.tsx` / `useMentalFocusDashboard.ts` — the progress calendar still consumes them.

- [ ] **Step 2: Typecheck + lint + full test**

```bash
cd frontend && npm run typecheck && npm run lint && npm run test -- --run
git add frontend/src/pages/Fitness.tsx
git commit -m "feat(coach): render FocusCoachDashboard on the Fitness mental tab"
```

---

### Task 9: Lint + Full Test Gates

- [ ] **Step 1: Backend full gate**

```bash
cd backend && uv run pytest tests/domains/test_focus_coach.py tests/ai/test_focus_coach_composer.py tests/domains/test_mental.py -v
cd backend && uv run ruff check . && uv run ruff format .
```

- [ ] **Step 2: Frontend full gate**

```bash
cd frontend && npm run typecheck && npm run lint && npm run test -- --run
```

- [ ] **Step 3: Acceptance criteria walkthrough**

Confirm each spec AC is covered:
- AC1 → `test_focus_coach_endpoint_returns_three_layers_empty_when_no_data`
- AC2 → same + signal `returns_none` tests
- AC3 → `test_focus_coach_fallback_when_llm_fails` + component test
- AC4 → component test "marks below-baseline"
- AC5 → `test_follow_through_counts_done_missed_and_rate` + component
- AC6 → `test_focus_coach_fallback_when_llm_fails`
- AC7 → `test_old_focus_dashboard_endpoint_still_works`
- AC8 → component test "expands today drill-in"

- [ ] **Step 4: Final commit**

```bash
git add -A && git commit -m "chore(coach): final lint and format pass" --allow-empty
```

---

## Notes for the implementer

- **Piece 2 shape assumptions.** This plan assumes `SessionFeedback(user_id, time_block_id, focus_rating, work_rating, note)` and that `TimeBlock.status` holds `done`/`missed`. If Piece 2 names fields differently, update `coach_signals.py` / `coach_service.py` in lockstep — the Prerequisites test (Task 1) is the canary.
- **No caching/precompute in v1.** `compute_trend` loops `get_focus_dashboard` per day (same pattern as `progress/service.py:262`). Defer caching until measured.
- **Composer raising vs caller fallback.** Mirrors `GoalNudgeComposer`: composer raises on LLM failure; `get_focus_coach` catches per-signal so one bad call never blanks the whole coach (AC6).
- **Determinism first.** Signal detection is rule-based and unit-testable without an LLM. The LLM only *words* the insight.
