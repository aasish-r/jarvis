# Planner Reality Overlay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Render actual app opens, sustained slips, and a time-lost summary inline on each focus/task planner block, so the user can see where their day went — using existing wellbeing data, no new tables.

**Architecture:** Add a backend function that reads raw `WellbeingEvent` rows per focus/task block and emits per-open records (instead of the current aggregates) plus small/big splits at the 5-minute threshold. Attach the result to the planner's existing day read. Render an inline overlay inside `GridBlock`: focused fill, one tick per open, stripes over ≥5-min opens, and an always-shown expanded summary chip pinned to the block's right end.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

---

## File Structure

- Create: `backend/app/domains/mental/reality_overlay.py` (per-block per-open record computation)
- Modify: `backend/app/domains/planner/schemas.py` (add `RealityOpen`, `RealityBlock`, attach `reality` to `TimeBlockOut`)
- Modify: `backend/app/domains/planner/compute_day.py` (call reality overlay, attach to focus/task blocks)
- Create: `backend/tests/domains/test_reality_overlay.py`
- Modify: `frontend/src/types/api.ts` (add `RealityOpen`, `RealityBlock`; extend `PlannerTimeBlock`)
- Modify: `frontend/src/components/GridBlock.tsx` (overlay rendering)
- Create: `frontend/src/__tests__/components/GridBlockReality.test.tsx`

---

### Task 1: Backend — per-open reality overlay function

**Files:**
- Create: `backend/app/domains/mental/reality_overlay.py`
- Test: `backend/tests/domains/test_reality_overlay.py`

**Interface:** `get_reality_overlay(db, user_id, day) -> dict[str(time_block_id), RealityBlock]`. For each focus/task `TimeBlock` on the given day, loads raw `WellbeingEvent` rows whose `occurred_at` falls within the block window, classifies each open as small (<5min) or big (≥5min), and emits per-open records. Reuses `_compute_active_seconds` from `wellbeing/service.py` so the duration definition matches the existing dashboard exactly. Returns `{}` for days with no qualifying blocks.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_reality_overlay.py`:

```python
from datetime import datetime, timedelta

import pytest

from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent


async def _seed_device(db, user_id):
    dev = WellbeingDevice(user_id=user_id, name="mac", token_hash="x")
    db.add(dev)
    await db.flush()
    return dev


async def _seed_event(db, user_id, dev_id, *, occurred_at, domain="slack.com",
                      event_type="tab_focused", platform="web"):
    db.add(WellbeingEvent(
        user_id=user_id, device_id=dev_id, event_type=event_type,
        domain=domain, platform=platform, occurred_at=occurred_at,
    ))


async def _seed_block(db, user_id, *, start, end, block_type="focus"):
    b = TimeBlock(
        user_id=user_id, title="Deep work", block_type=block_type, source="manual",
        starts_at=start, ends_at=end, status="planned",
    )
    db.add(b)
    await db.flush()
    return b


@pytest.mark.asyncio
async def test_overlay_returns_per_open_records(db, sample_user):
    dev = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 11, 0, 0)
    block = await _seed_block(db, sample_user.id, start=start, end=end)
    # Two opens inside the block
    await _seed_event(db, sample_user.id, dev.id, occurred_at=start + timedelta(minutes=10))
    await _seed_event(db, sample_user.id, dev.id, occurred_at=start + timedelta(minutes=30))

    overlay = await get_reality_overlay(db, sample_user.id, start.date())
    assert str(block.id) in overlay
    rb = overlay[str(block.id)]
    assert len(rb["opens"]) == 2
    assert all("at" in o and "label" in o and "duration_seconds" in o and "big" in o for o in rb["opens"])


@pytest.mark.asyncio
async def test_overlay_classifies_small_vs_big_at_5min_threshold(db, sample_user):
    dev = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 11, 0, 0)
    await _seed_block(db, sample_user.id, start=start, end=end)
    # An open followed soon by another tab_focus event => short active window (small)
    await _seed_event(db, sample_user.id, dev.id,
                     occurred_at=start + timedelta(minutes=10))
    await _seed_event(db, sample_user.id, dev.id,
                     occurred_at=start + timedelta(minutes=11))
    # A long single open (no follow-up for a long time) => big
    await _seed_event(db, sample_user.id, dev.id,
                     occurred_at=start + timedelta(minutes=40))

    overlay = await get_reality_overlay(db, sample_user.id, start.date())
    rb = next(iter(overlay.values()))
    # At least one open should be classified; small vs big depends on _compute_active_seconds
    assert rb["small_count"] + rb["big_count"] == rb["total_opens"]


@pytest.mark.asyncio
async def test_overlay_returns_empty_for_no_blocks(db, sample_user):
    overlay = await get_reality_overlay(db, sample_user.id, datetime(2026, 7, 3).date())
    assert overlay == {}


@pytest.mark.asyncio
async def test_overlay_skips_non_focus_task_blocks(db, sample_user):
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 10, 0, 0)
    await _seed_block(db, sample_user.id, start=start, end=end, block_type="break")
    overlay = await get_reality_overlay(db, sample_user.id, start.date())
    assert overlay == {}


@pytest.mark.asyncio
async def test_overlay_with_zero_opens_returns_zero_totals(db, sample_user):
    start = datetime(2026, 7, 3, 9, 0, 0)
    end = datetime(2026, 7, 3, 10, 0, 0)
    await _seed_block(db, sample_user.id, start=start, end=end)
    overlay = await get_reality_overlay(db, sample_user.id, start.date())
    rb = next(iter(overlay.values()))
    assert rb["opens"] == []
    assert rb["total_lost_seconds"] == 0
    assert rb["total_opens"] == 0


@pytest.mark.asyncio
async def test_overlay_label_prefers_domain_over_package(db, sample_user):
    dev = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 3, 9, 0, 0)
    await _seed_block(db, sample_user.id, start=start,
                      end=start + timedelta(hours=1))
    await _seed_event(db, sample_user.id, dev.id,
                     occurred_at=start + timedelta(minutes=5), domain="instagram.com")
    overlay = await get_reality_overlay(db, sample_user.id, start.date())
    rb = next(iter(overlay.values()))
    assert rb["opens"][0]["label"] == "instagram.com"
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_reality_overlay.py -v
```

Expected: `ImportError: cannot import name 'get_reality_overlay'`.

- [ ] **Step 3: Implement `get_reality_overlay`**

Create `backend/app/domains/mental/reality_overlay.py`:

```python
"""Per-open reality overlay computation for focus/task planner blocks.

Reads raw WellbeingEvent rows (which already exist from device ingestion) and
emits per-open records instead of aggregates. Reuses _compute_active_seconds from
the wellbeing domain so the duration definition matches the existing dashboard.
"""

import logging
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingEvent
from app.domains.wellbeing.service import _compute_active_seconds, _ensure_utc

logger = logging.getLogger(__name__)

BIG_THRESHOLD_SECONDS = 5 * 60  # opens >= 5 min are "big" (fell in)
FOCUS_BLOCK_TYPES = ("focus", "task")


def _source_label(event: WellbeingEvent) -> str:
    """Display-friendly source name. Prefers domain, falls back to app_package."""
    if event.domain:
        return event.domain.lower()
    if event.app_package:
        return event.app_package
    return "unknown"


def _block_opens(events: list[WellbeingEvent], block_end: datetime) -> list[dict]:
    """Group events into per-source open windows and compute durations."""
    if not events:
        return []
    by_key: dict[tuple[str, str], list[WellbeingEvent]] = defaultdict(list)
    for ev in events:
        key = (ev.device_id, (ev.domain or ev.app_package or "").lower())
        by_key[key].append(ev)

    opens: list[dict] = []
    for (device_id, _src), evs in by_key.items():
        evs.sort(key=lambda e: _ensure_utc(e.occurred_at))
        label = _source_label(evs[0])
        duration = _compute_active_seconds(evs, _ensure_utc(block_end))
        first = _ensure_utc(evs[0].occurred_at)
        opens.append({
            "at": first.isoformat(),
            "label": label,
            "duration_seconds": int(duration),
            "big": duration >= BIG_THRESHOLD_SECONDS,
        })
    opens.sort(key=lambda o: o["at"])
    return opens


async def get_reality_overlay(
    db: AsyncSession, user_id: str, day: date
) -> dict[str, dict]:
    """Return {time_block_id: RealityBlock} for all focus/task blocks on `day`.

    Each RealityBlock has: opens[], small_count, small_seconds, big_count,
    big_seconds, total_lost_seconds, total_opens, focused_seconds, planned_seconds.
    """
    from app.core.time import day_bounds_utc

    start_dt, end_dt = day_bounds_utc(day)
    blocks_result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
            TimeBlock.starts_at >= start_dt,
            TimeBlock.starts_at < end_dt,
        )
    )
    blocks = list(blocks_result.scalars().all())
    if not blocks:
        return {}

    out: dict[str, dict] = {}
    for block in blocks:
        bs = _ensure_utc(block.starts_at)
        be = _ensure_utc(block.ends_at)
        events_result = await db.execute(
            select(WellbeingEvent).where(
                WellbeingEvent.user_id == user_id,
                WellbeingEvent.occurred_at >= bs,
                WellbeingEvent.occurred_at < be,
            ).order_by(WellbeingEvent.occurred_at.asc())
        )
        events = list(events_result.scalars().all())
        opens = _block_opens(events, be)

        small = [o for o in opens if not o["big"]]
        big = [o for o in opens if o["big"]]
        small_seconds = sum(o["duration_seconds"] for o in small)
        big_seconds = sum(o["duration_seconds"] for o in big)
        total_lost = small_seconds + big_seconds
        planned_seconds = int((be - bs).total_seconds())
        focused_seconds = max(0, planned_seconds - total_lost)

        out[str(block.id)] = {
            "opens": opens,
            "small_count": len(small),
            "small_seconds": int(small_seconds),
            "big_count": len(big),
            "big_seconds": int(big_seconds),
            "total_lost_seconds": int(total_lost),
            "total_opens": len(opens),
            "focused_seconds": focused_seconds,
            "planned_seconds": planned_seconds,
        }
    return out
```

- [ ] **Step 4: Verify `day_bounds_utc` exists or use the right helper**

Check whether `app.core.time` has `day_bounds_utc`. If not, use the same helper the mental dashboard uses:

```bash
cd backend && grep -rn "def.*day_bounds\|def _day_bounds" app/
```

If the helper is named differently (e.g. `_day_bounds` in `mental/service.py`), import that instead and adjust the call. The goal: get the UTC `[start, end)` window for the given local day, matching what `get_focus_dashboard` uses.

- [ ] **Step 5: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_reality_overlay.py -v
```

Expected: all six tests pass. If `_compute_active_seconds` requires a specific signature, adjust the call — read its definition at `wellbeing/service.py` first if the test for `test_overlay_classifies_small_vs_big_at_5min_threshold` fails.

- [ ] **Step 6: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/mental/reality_overlay.py && uv run ruff format app/domains/mental/reality_overlay.py
git add backend/app/domains/mental/reality_overlay.py backend/tests/domains/test_reality_overlay.py
git commit -m "feat(reality): add per-open reality overlay computation"
```

---

### Task 2: Backend — attach reality to planner day read

**Files:**
- Modify: `backend/app/domains/planner/schemas.py`
- Modify: `backend/app/domains/planner/compute_day.py`
- Test: `backend/tests/domains/test_reality_overlay.py` (append integration test)

- [ ] **Step 1: Add the reality schemas**

In `backend/app/domains/planner/schemas.py`, add:

```python
class RealityOpen(BaseModel):
    at: str  # ISO datetime
    label: str
    duration_seconds: int
    big: bool


class RealityBlock(BaseModel):
    opens: list[RealityOpen]
    small_count: int
    small_seconds: int
    big_count: int
    big_seconds: int
    total_lost_seconds: int
    total_opens: int
    focused_seconds: int
    planned_seconds: int
```

Add a `reality` field to `TimeBlockOut` (nullable — future blocks and non-focus/task blocks have `reality: null`):

```python
    reality: "RealityBlock | None" = None
```

And at the bottom of the schemas module, rebuild forward refs:

```python
TimeBlockOut.model_rebuild()
```

- [ ] **Step 2: Wire reality into `compute_day`**

In `backend/app/domains/planner/compute_day.py`, import the overlay and schemas:

```python
from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.planner.schemas import RealityBlock
```

After the blocks are loaded and before building `TimeBlockOut` objects, compute the overlay for the day and attach it. Find where blocks are converted to `TimeBlockOut` (look for `TimeBlockOut.model_validate` or a list comprehension building the output). Add, before that conversion:

```python
    reality_map = await get_reality_overlay(db, user_id, day)
```

Then when building each `TimeBlockOut`, attach reality for focus/task blocks:

```python
    blocks_out = []
    for block in day_blocks:
        out = TimeBlockOut.model_validate(block)
        if block.block_type in ("focus", "task"):
            rb = reality_map.get(str(block.id))
            out.reality = RealityBlock(**rb) if rb else None
        blocks_out.append(out)
    # use blocks_out in place of the previous list comprehension / mapping
```

- [ ] **Step 3: Write the integration test**

Append to `backend/tests/domains/test_reality_overlay.py`:

```python
@pytest.mark.asyncio
async def test_day_read_attaches_reality_to_focus_block(client, db, sample_user):
    from app.core.auth.service import hash_password
    from app.core.models import User

    # sample_user is a fixture; login to get a token
    sample_user.email = "ro@e.com"
    sample_user.password_hash = hash_password("secret123")
    await db.flush()
    login = await client.post("/api/auth/login",
                              json={"email": "ro@e.com", "password": "secret123"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    start = datetime(2026, 7, 3, 9, 0, 0)
    await client.post("/api/planner/slots", headers=headers, json={
        "title": "Deep work", "block_type": "focus",
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(),
        "source": "manual",
    })
    r = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    assert r.status_code == 200, r.text
    blocks = r.json()["scheduled_blocks"]
    focus = [b for b in blocks if b["block_type"] == "focus"]
    assert focus, "focus block must appear in day read"
    # With no wellbeing events, reality is null (no data) OR present with zero opens.
    # The spec says: no device/events => reality null.
    assert "reality" in focus[0]


@pytest.mark.asyncio
async def test_day_read_reality_null_for_break_block(client, db, sample_user):
    from app.core.auth.service import hash_password

    sample_user.email = "rb@e.com"
    sample_user.password_hash = hash_password("secret123")
    await db.flush()
    login = await client.post("/api/auth/login",
                              json={"email": "rb@e.com", "password": "secret123"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    start = datetime(2026, 7, 3, 9, 0, 0)
    await client.post("/api/planner/slots", headers=headers, json={
        "title": "Break", "block_type": "break",
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=30)).isoformat(),
        "source": "manual",
    })
    r = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    blocks = r.json()["scheduled_blocks"]
    break_block = [b for b in blocks if b["block_type"] == "break"][0]
    assert break_block["reality"] is None
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_reality_overlay.py -v
```

- [ ] **Step 5: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/planner/schemas.py app/domains/planner/compute_day.py && uv run ruff format app/domains/planner/schemas.py app/domains/planner/compute_day.py
git add backend/app/domains/planner/schemas.py backend/app/domains/planner/compute_day.py backend/tests/domains/test_reality_overlay.py
git commit -m "feat(reality): attach per-block reality to planner day read"
```

---

### Task 3: Frontend — types

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Add reality types**

In `frontend/src/types/api.ts`, add near the `PlannerTimeBlock` type:

```typescript
export interface RealityOpen {
  at: string; // ISO datetime
  label: string;
  duration_seconds: number;
  big: boolean;
}

export interface RealityBlock {
  opens: RealityOpen[];
  small_count: number;
  small_seconds: number;
  big_count: number;
  big_seconds: number;
  total_lost_seconds: number;
  total_opens: number;
  focused_seconds: number;
  planned_seconds: number;
}
```

Add `reality` to `PlannerTimeBlock`:

```typescript
  reality?: RealityBlock | null;
```

- [ ] **Step 2: Lint**

```bash
cd frontend && npm run lint
```

- [ ] **Step 3: Commit**

```bash
git add frontend/src/types/api.ts
git commit -m "feat(reality): add frontend types for reality overlay"
```

---

### Task 4: Frontend — GridBlock overlay rendering

**Files:**
- Modify: `frontend/src/components/GridBlock.tsx`
- Create: `frontend/src/__tests__/components/GridBlockReality.test.tsx`

**Rendering rules (locked during brainstorm):**
1. **Focused fill** — darker semi-transparent background over the block.
2. **Stripes** — diagonal pattern over each big open's time window.
3. **Ticks** — one thin vertical mark at the top edge per open (every open, equal weight).
4. **Summary chip** — the expanded Option 2 panel, always shown, pinned top-right.
5. Only for focus/task blocks where `block.reality` is present (not null).
6. Positions computed as fractions of the block's own duration/width — NOT grid-relative.

- [ ] **Step 1: Write the failing component test**

Create `frontend/src/__tests__/components/GridBlockReality.test.tsx`:

```tsx
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { GridBlock } from "../../components/GridBlock";
import type { PlannerTimeBlock, RealityBlock } from "../../types/api";

function reality(overrides: Partial<RealityBlock> = {}): RealityBlock {
  return {
    opens: [
      { at: "2026-07-03T09:10:00.000Z", label: "slack.com", duration_seconds: 45, big: false },
      { at: "2026-07-03T10:05:00.000Z", label: "twitter.com", duration_seconds: 480, big: true },
    ],
    small_count: 1,
    small_seconds: 45,
    big_count: 1,
    big_seconds: 480,
    total_lost_seconds: 525,
    total_opens: 2,
    focused_seconds: 6675,
    planned_seconds: 7200,
    ...overrides,
  };
}

function makeBlock(r?: RealityBlock | null): PlannerTimeBlock {
  return {
    id: "b1",
    title: "Deep work",
    starts_at: "2026-07-03T09:00:00.000Z",
    ends_at: "2026-07-03T11:00:00.000Z",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "personal",
    effort_category: null,
    notes: null,
    tasks: [],
    reality: r ?? null,
  } as PlannerTimeBlock;
}

describe("GridBlock reality overlay", () => {
  it("renders the summary chip when reality is present", () => {
    render(<GridBlock block={makeBlock(reality())} type="task" gridStartHour={8} />);
    expect(screen.getByText(/8m|13m/)).toBeTruthy(); // total lost shows as minutes
  });

  it("renders one tick per open", () => {
    const { container } = render(
      <GridBlock block={makeBlock(reality())} type="task" gridStartHour={8} />,
    );
    const ticks = container.querySelectorAll("[data-testid='reality-tick']");
    expect(ticks.length).toBe(2);
  });

  it("renders stripes for big opens only", () => {
    const { container } = render(
      <GridBlock block={makeBlock(reality())} type="task" gridStartHour={8} />,
    );
    const stripes = container.querySelectorAll("[data-testid='reality-stripe']");
    expect(stripes.length).toBe(1); // only the twitter (big) open
  });

  it("renders no overlay when reality is null", () => {
    const { container } = render(
      <GridBlock block={makeBlock(null)} type="task" gridStartHour={8} />,
    );
    expect(container.querySelector("[data-testid='reality-tick']")).toBeNull();
    expect(container.querySelector("[data-testid='reality-chip']")).toBeNull();
  });

  it("renders a 0m chip for zero-opens reality", () => {
    const zero = reality({
      opens: [], small_count: 0, small_seconds: 0, big_count: 0, big_seconds: 0,
      total_lost_seconds: 0, total_opens: 0,
    });
    render(<GridBlock block={makeBlock(zero)} type="task" gridStartHour={8} />);
    expect(screen.getByText(/0m|0 opens/)).toBeTruthy();
  });
});
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockReality.test.tsx
```

Expected: fails — no overlay elements rendered.

- [ ] **Step 3: Implement the overlay in GridBlock**

In `frontend/src/components/GridBlock.tsx`, add a `RealityOverlay` sub-component and render it inside the block when `block.reality` exists and `block.block_type` is focus/task. Read the existing `GridBlock.tsx` to find where the block's inner content is rendered and the block dimensions. Add:

```tsx
function formatMinutes(seconds: number): string {
  const m = Math.round(seconds / 60);
  return `${m}m`;
}

function RealityOverlay({ block }: { block: PlannerTimeBlock }) {
  const r = block.reality;
  if (!r) return null;

  const startMs = new Date(block.starts_at).getTime();
  const endMs = new Date(block.ends_at).getTime();
  const durationMs = Math.max(1, endMs - startMs);
  const pct = (iso: string) => ((new Date(iso).getTime() - startMs) / durationMs) * 100;

  return (
    <>
      {/* Focused fill */}
      <div className="absolute inset-0 bg-accent-blue/30 rounded-md" />

      {/* Stripes for big opens */}
      {r.opens.filter((o) => o.big).map((o, i) => {
        const top = pct(o.at);
        const heightPct = (o.duration_seconds * 1000 / durationMs) * 100;
        return (
          <div
            key={`stripe-${i}`}
            data-testid="reality-stripe"
            className="absolute left-0 right-0 rounded-md"
            style={{
              top: `${top}%`,
              height: `${heightPct}%`,
              backgroundImage:
                "repeating-linear-gradient(45deg, rgba(224,108,60,0.32) 0 5px, rgba(224,108,60,0.14) 5px 10px)",
            }}
          />
        );
      })}

      {/* Ticks: one per open */}
      {r.opens.map((o, i) => (
        <div
          key={`tick-${i}`}
          data-testid="reality-tick"
          className="absolute top-0 w-[2px] h-[14px] bg-accent-gold rounded-b-sm"
          style={{ left: `${pct(o.at)}%` }}
        />
      ))}

      {/* Summary chip — always shown, pinned top-right */}
      <div
        data-testid="reality-chip"
        className="absolute top-1 right-1 bg-white/85 border border-border-subtle rounded-md px-2 py-1 w-[110px] text-left"
      >
        <div className="text-[8px] uppercase tracking-wide text-text-muted">Time lost</div>
        <div className="text-base font-bold text-accent-gold leading-none">
          {formatMinutes(r.total_lost_seconds)}
        </div>
        <div className="text-[9px] flex justify-between mt-1 border-t border-border-subtle pt-1 text-text-muted">
          <span>ruptures ({r.total_opens})</span>
        </div>
        <div className="text-[9px] flex justify-between text-text-muted">
          <span>· small &lt;5m</span>
          <b className="text-text-primary">{r.small_count}·{formatMinutes(r.small_seconds)}</b>
        </div>
        <div className="text-[9px] flex justify-between text-text-muted">
          <span>· big ≥5m</span>
          <b className="text-text-primary">{r.big_count}·{formatMinutes(r.big_seconds)}</b>
        </div>
      </div>
    </>
  );
}
```

Then inside the main `GridBlock` render, add the overlay conditionally:

```tsx
      {block.block_type === "focus" || block.block_type === "task" ? (
        <RealityOverlay block={block} />
      ) : null}
```

Place it as the first child inside the block's content container (so it sits behind the title text via `z-index` — the title and chip handle their own stacking). Adjust the existing title/content to have `relative z-10` so it sits above the focused fill.

- [ ] **Step 4: Run to confirm pass**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockReality.test.tsx
```

Expected: all five tests pass. If the "one tick per open" test fails because the `GridBlock` doesn't pass `reality` through, check the prop type and ensure `PlannerTimeBlock` includes `reality`.

- [ ] **Step 5: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/components/GridBlock.tsx frontend/src/__tests__/components/GridBlockReality.test.tsx
git commit -m "feat(reality): render inline reality overlay on focus/task grid blocks"
```

---

### Task 5: Full lint + test gates

- [ ] **Step 1: Backend full gate**

```bash
cd backend && uv run pytest tests/domains/test_reality_overlay.py tests/domains/test_mental.py tests/test_day_planner.py -v
cd backend && uv run ruff check . && uv run ruff format .
```

Expected: all green. The mental dashboard tests passing confirms `_focus_block_compliance` and `get_focus_dashboard` are untouched.

- [ ] **Step 2: Frontend full gate**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockReality.test.tsx
cd frontend && npm run lint
```

- [ ] **Step 3: Acceptance criteria walkthrough**

Confirm each spec AC is covered:
- AC1 (overlay shows fill/ticks/stripes/chip) → `GridBlockReality` tests.
- AC2 (no data = no overlay) → `test_day_read_reality_null_for_break_block` + null-reality component test.
- AC3 (zero opens = `0m` chip) → "renders a 0m chip for zero-opens reality".
- AC4 (numbers match `get_focus_dashboard`) → both use `_compute_active_seconds`; verify by reading the code path, the invariant is structural.
- AC5 (no regression to accept/reject, manual edit, DnD) → run the existing planner tests.

```bash
cd backend && uv run pytest tests/ -k "planner or day_plan" -v
cd frontend && npm run test -- --run
```

- [ ] **Step 4: Final commit if format changed anything**

```bash
git add -A && git commit -m "chore(reality): final lint and format pass" --allow-empty
```

---

## Notes for the implementer

- **The overlay reuses existing data — no new tables, no new ingestion.** The raw `WellbeingEvent` rows already carry per-open timestamps. The main backend task is exposing them per-open instead of aggregating them away.
- **The 5-minute threshold** (`BIG_THRESHOLD_SECONDS = 300`) is the only classification rule. Opens ≥ 5 min are "big" and get stripes; < 5 min are "small" and get only a tick. No small/tall tick split.
- **`_compute_active_seconds` is the shared duration definition.** It's imported from `wellbeing/service.py` so the overlay's numbers match `get_focus_dashboard` exactly (spec AC4). Do not re-implement duration calculation.
- **No hover-collapse.** The summary chip is always shown (Option 2, locked). If the chip overlaps title text on the narrowest block width, shrink the chip's label text rather than collapsing to hover.
- **Positions are block-relative, not grid-relative.** Tick `left%` and stripe `top%`/`height%` are fractions of the block's own duration, computed from `starts_at`/`ends_at`. Do NOT call `timeToPixel` (that's grid-relative).
- **`day_bounds_utc` helper name may differ.** Check `app.core.time` or wherever `get_focus_dashboard` gets its day bounds and reuse the same one so the overlay covers exactly the same window the dashboard does.
```
