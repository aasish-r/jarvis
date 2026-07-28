# Planner Day-Wide Digital Wellbeing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add day-wide digital wellbeing distraction bands to `/planner` and a permanent right-rail aggregate card, using the existing planner day read and wellbeing service boundary.

**Architecture:** Keep `GET /api/planner/day` as the single read boundary for the planner. Extend the planner payload with one nested `digital_wellbeing` object derived from `app.domains.wellbeing.service`, render read-only distraction bands inside `TimeGrid`, and pin a compact wellbeing card at the top of `ReasoningRail` without changing planner interactions.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

## Global Constraints

- No new route or tab.
- No new drag, hover, or editing interaction for distraction data.
- No replacement of the current `RealityOverlay`.
- No historical trend dashboard beyond what fits in a compact planner rail card.
- No new ingestion pipeline.
- No planner behavior changes for slot creation, dragging, editing, AI accept/reject, or session lifecycle.
- The planner should continue reading through the wellbeing service boundary. Do not let the planner join wellbeing tables directly.
- Keep planner on one fetch if practical.
- The selected planner date is the source of truth.
- Future days should return no distraction segments and empty or zeroed aggregates.
- Existing merged-source behavior should remain intact, especially `youtube.com` and the Android YouTube package.
- Stay inside the current warm Jarvis planner styling.
- Do not introduce new charting components or a new dashboard aesthetic.

---

## File Structure

- Modify `backend/app/domains/wellbeing/schemas.py`: add planner-day segment and aggregate response models that can be nested under the planner payload.
- Modify `backend/app/domains/wellbeing/service.py`: add a day-level helper that returns normalized distraction segments plus totals/top distractions/focus-block compliance for one date.
- Modify `backend/app/domains/planner/schemas.py`: add `DigitalWellbeingSegmentOut`, `DigitalWellbeingTotalsOut`, `DigitalWellbeingOut`, and `digital_wellbeing` to `DayPlan`.
- Modify `backend/app/domains/planner/compute_day.py`: populate `DayPlan.digital_wellbeing` from the new wellbeing helper while preserving current `reality` attachment.
- Modify `backend/tests/domains/test_planner_compute_day.py`: cover the new planner day payload shape and empty-state behavior.
- Modify `backend/tests/domains/test_reality_overlay.py`: add source-normalization and overlap-tagging coverage if the helper reuses the same label logic.
- Modify `frontend/src/types/api.ts`: add TypeScript types for planner day-wide wellbeing payload.
- Add `frontend/src/components/PlannerDistractionOverlay.tsx`: focused render-only layer for the day-wide grid bands.
- Add `frontend/src/components/DigitalWellbeingRailCard.tsx`: focused top card for the planner rail.
- Modify `frontend/src/components/TimeGrid.tsx`: mount the overlay behind `GridBlock`s and feed it selected-day segments.
- Modify `frontend/src/components/ReasoningRail.tsx`: always render the wellbeing card before proposal or idle reasoning content.
- Modify `frontend/src/pages/Planner.tsx`: pass `dayPlan.digital_wellbeing` to `TimeGrid` and `ReasoningRail`.
- Modify `frontend/src/__tests__/pages/Planner.test.tsx`: assert the planner wires digital wellbeing into both center and rail surfaces.
- Add `frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx`: verify band rendering, minimum-height behavior, and pointer-event neutrality.
- Add `frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx`: verify totals, ranked culprits, compliance rows, and empty state.

### Task 1: Build The Backend Day-Wide Wellbeing Payload

**Files:**
- Modify: `backend/app/domains/wellbeing/schemas.py`
- Modify: `backend/app/domains/wellbeing/service.py`
- Test: `backend/tests/domains/test_reality_overlay.py`

**Interfaces:**
- Produces: `PlannerDaySegment`, `PlannerDayTotals`, `PlannerDayWellbeing` in `backend/app/domains/wellbeing/schemas.py`
- Produces: `async def planner_day_wellbeing(db: AsyncSession, user_id: str, day: date, *, focus_blocks: list[tuple[datetime, datetime]] | None = None) -> dict`
- Consumes: `summary(...)`, `_compute_active_seconds(...)`, `_ensure_utc(...)`, existing rollup/event models

- [ ] **Step 1: Write the failing backend tests**

Append to `backend/tests/domains/test_reality_overlay.py`:

```python
@pytest.mark.asyncio
async def test_planner_day_wellbeing_returns_segments_and_totals(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 10, 0, 0)
    await _seed_event(db, sample_user.id, device.id, occurred_at=start, domain="x.com")
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=7),
        domain="x.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(db, sample_user.id, start.date())

    assert payload["totals"]["lost_minutes"] == 7
    assert payload["totals"]["opens"] == 1
    assert payload["segments"][0]["label"] == "x.com"
    assert payload["segments"][0]["active_minutes"] == 7


@pytest.mark.asyncio
async def test_planner_day_wellbeing_marks_focus_overlap_and_merges_youtube(db, sample_user):
    device = await _seed_device(db, sample_user.id)
    start = datetime(2026, 7, 4, 11, 0, 0)
    focus_window = [(start, start + timedelta(minutes=30))]
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=2),
        domain="youtube.com",
    )
    await _seed_event(
        db,
        sample_user.id,
        device.id,
        occurred_at=start + timedelta(minutes=8),
        domain="youtube.com",
        event_type="tab_blurred",
    )

    payload = await planner_day_wellbeing(
        db,
        sample_user.id,
        start.date(),
        focus_blocks=focus_window,
    )

    assert payload["segments"][0]["overlaps_planned_focus"] is True
    assert payload["top_distractions"][0]["domain"] == "youtube.com"
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_reality_overlay.py -q
```

Expected: FAIL with `NameError: planner_day_wellbeing is not defined` or missing payload keys.

- [ ] **Step 3: Add planner-day wellbeing schemas**

In `backend/app/domains/wellbeing/schemas.py`, add:

```python
class PlannerDayTotals(BaseModel):
    lost_minutes: int
    opens: int


class PlannerDaySegment(BaseModel):
    start: datetime
    end: datetime
    label: str
    opens: int
    active_minutes: int
    category: str
    overlaps_planned_focus: bool


class PlannerDayWellbeing(BaseModel):
    totals: PlannerDayTotals
    segments: list[PlannerDaySegment]
    top_distractions: list[TopDistraction]
    focus_block_compliance: list[FocusBlockCompliance] = []
```

- [ ] **Step 4: Implement the minimal helper in `wellbeing.service`**

Add a helper near `summary(...)` in `backend/app/domains/wellbeing/service.py`:

```python
def _segment_overlaps_focus(
    start_dt: datetime,
    end_dt: datetime,
    focus_blocks: list[tuple[datetime, datetime]],
) -> bool:
    return any(start_dt < _ensure_utc(block_end) and end_dt > _ensure_utc(block_start) for block_start, block_end in focus_blocks)


async def planner_day_wellbeing(
    db: AsyncSession,
    user_id: str,
    day: date,
    *,
    focus_blocks: list[tuple[datetime, datetime]] | None = None,
) -> dict:
    start_dt, end_dt = _range_bounds(day, day)
    focus_blocks = focus_blocks or []
    summary_payload = await summary(db, user_id, day, day, focus_blocks=focus_blocks)
    result = await db.execute(
        select(WellbeingEvent)
        .where(
            WellbeingEvent.user_id == user_id,
            WellbeingEvent.occurred_at >= start_dt,
            WellbeingEvent.occurred_at < end_dt,
        )
        .order_by(WellbeingEvent.occurred_at.asc())
    )
    events = list(result.scalars().all())
    segments: list[dict] = []
    for events_for_source in _group_session_events(events).values():
        segment = _events_to_segment(events_for_source, focus_blocks)
        if segment is not None:
            segments.append(segment)
    return {
        "totals": {
            "lost_minutes": round(summary_payload["totals"]["active_seconds"] / 60),
            "opens": summary_payload["totals"]["opens"],
        },
        "segments": segments,
        "top_distractions": summary_payload["top_distractions"],
        "focus_block_compliance": summary_payload["focus_block_compliance"],
    }
```

Keep `_group_session_events(...)` and `_events_to_segment(...)` private helpers in the same file. Reuse existing source labeling logic instead of adding a second label map.

- [ ] **Step 5: Re-run the backend tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_reality_overlay.py -q
```

Expected: PASS for the new segment/totals tests and existing overlay tests.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/wellbeing/schemas.py backend/app/domains/wellbeing/service.py backend/tests/domains/test_reality_overlay.py
git commit -m "feat: add planner day wellbeing payload"
```

### Task 2: Attach Day-Wide Wellbeing To The Planner Day Boundary

**Files:**
- Modify: `backend/app/domains/planner/schemas.py`
- Modify: `backend/app/domains/planner/compute_day.py`
- Test: `backend/tests/domains/test_planner_compute_day.py`

**Interfaces:**
- Consumes: `planner_day_wellbeing(...) -> dict`
- Produces: `DayPlan.digital_wellbeing: DigitalWellbeingOut | None`
- Produces: `compute_day(...)` returning the enriched planner payload without changing existing route shape

- [ ] **Step 1: Write the failing planner day tests**

Append to `backend/tests/domains/test_planner_compute_day.py`:

```python
async def _seed_device(db, user_id: str):
    device = WellbeingDevice(user_id=user_id, name="mac", token_hash="x")
    db.add(device)
    await db.flush()
    return device


async def _seed_event(db, user_id: str, device_id: str, *, occurred_at: datetime, domain: str, event_type: str = "tab_focused"):
    db.add(
        WellbeingEvent(
            user_id=user_id,
            device_id=device_id,
            event_type=event_type,
            domain=domain,
            platform="web",
            occurred_at=occurred_at,
        )
    )


async def test_compute_day_includes_digital_wellbeing_empty_state(client, auth_and_user, mock_gcal_empty):
    headers, _ = auth_and_user
    res = await client.get("/api/planner/day?date=2026-07-04", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["digital_wellbeing"]["totals"] == {"lost_minutes": 0, "opens": 0}
    assert body["digital_wellbeing"]["segments"] == []


async def test_compute_day_includes_digital_wellbeing_segments(client, auth_and_user, mock_gcal_empty, db):
    headers, user_id = auth_and_user
    device = await _seed_device(db, user_id)
    await _seed_event(
        db,
        user_id,
        device.id,
        occurred_at=datetime(2026, 7, 4, 10, 0, 0),
        domain="reddit.com",
    )
    await _seed_event(
        db,
        user_id,
        device.id,
        occurred_at=datetime(2026, 7, 4, 10, 6, 0),
        domain="reddit.com",
        event_type="tab_blurred",
    )
    await db.commit()

    res = await client.get("/api/planner/day?date=2026-07-04", headers=headers)
    body = res.json()
    assert body["digital_wellbeing"]["totals"]["opens"] == 1
    assert body["digital_wellbeing"]["segments"][0]["label"] == "reddit.com"
```

- [ ] **Step 2: Run the planner day tests to confirm they fail**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_planner_compute_day.py -q
```

Expected: FAIL with `KeyError: 'digital_wellbeing'`.

- [ ] **Step 3: Add planner day response models**

In `backend/app/domains/planner/schemas.py`, add:

```python
class DigitalWellbeingTotalsOut(BaseModel):
    lost_minutes: int
    opens: int


class DigitalWellbeingSegmentOut(BaseModel):
    start: datetime
    end: datetime
    label: str
    opens: int
    active_minutes: int
    category: str
    overlaps_planned_focus: bool


class DigitalWellbeingOut(BaseModel):
    totals: DigitalWellbeingTotalsOut
    segments: list[DigitalWellbeingSegmentOut]
    top_distractions: list[dict]
    focus_block_compliance: list[dict]
```

Then extend `DayPlan`:

```python
class DayPlan(BaseModel):
    date: date
    scheduled_blocks: list[TimeBlockOut]
    gcal_events: list[dict]
    unscheduled_tasks: list[TaskSummaryOut]
    guidelines: list[GuidelineProgressOut]
    digital_wellbeing: DigitalWellbeingOut
```

- [ ] **Step 4: Populate `digital_wellbeing` in `compute_day`**

In `backend/app/domains/planner/compute_day.py`, add the new import and reuse the scheduled block windows already loaded:

```python
from app.domains.wellbeing.service import planner_day_wellbeing

focus_windows = [
    (block.starts_at, block.ends_at)
    for block in day_blocks
    if block.block_type in {"focus", "task"}
]
digital_wellbeing = await planner_day_wellbeing(
    db,
    user_id,
    d,
    focus_blocks=focus_windows,
)

return DayPlan(
    date=d,
    scheduled_blocks=blocks_out,
    gcal_events=gcal_events,
    unscheduled_tasks=unscheduled_out,
    guidelines=guidelines_out,
    digital_wellbeing=digital_wellbeing,
)
```

Keep the existing `get_reality_overlay(...)` block logic unchanged.

- [ ] **Step 5: Re-run planner day tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_planner_compute_day.py tests/domains/test_reality_overlay.py -q
```

Expected: PASS, including existing compute-day coverage.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/planner/schemas.py backend/app/domains/planner/compute_day.py backend/tests/domains/test_planner_compute_day.py
git commit -m "feat: attach digital wellbeing to planner day"
```

### Task 3: Render Day-Wide Distraction Bands In The Planner Grid

**Files:**
- Modify: `frontend/src/types/api.ts`
- Add: `frontend/src/components/PlannerDistractionOverlay.tsx`
- Modify: `frontend/src/components/TimeGrid.tsx`
- Add: `frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx`

**Interfaces:**
- Consumes: `DayPlan["digital_wellbeing"]["segments"]`
- Produces: `PlannerDigitalWellbeingSegment` and `PlannerDigitalWellbeing` types
- Produces: `<PlannerDistractionOverlay segments={...} />`

- [ ] **Step 1: Write the failing overlay component tests**

Create `frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { PlannerDistractionOverlay } from "../../components/PlannerDistractionOverlay";

describe("PlannerDistractionOverlay", () => {
  it("renders one band per segment", () => {
    render(
      <PlannerDistractionOverlay
        segments={[
          {
            start: "2026-07-04T10:00:00",
            end: "2026-07-04T10:07:00",
            label: "x.com",
            opens: 3,
            active_minutes: 7,
            category: "social",
            overlaps_planned_focus: false,
          },
        ]}
      />,
    );

    expect(screen.getByTestId("planner-distraction-band")).toHaveTextContent("x.com");
  });

  it("marks the overlay layer as pointer-events-none", () => {
    render(<PlannerDistractionOverlay segments={[]} />);
    expect(screen.getByTestId("planner-distraction-overlay")).toHaveClass("pointer-events-none");
  });
});
```

- [ ] **Step 2: Run the frontend test to confirm it fails**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/components/PlannerDistractionOverlay.test.tsx
```

Expected: FAIL because `PlannerDistractionOverlay` does not exist.

- [ ] **Step 3: Add the planner wellbeing types**

In `frontend/src/types/api.ts`, add:

```ts
export interface PlannerDigitalWellbeingTotals {
  lost_minutes: number;
  opens: number;
}

export interface PlannerDigitalWellbeingSegment {
  start: string;
  end: string;
  label: string;
  opens: number;
  active_minutes: number;
  category: string;
  overlaps_planned_focus: boolean;
}

export interface PlannerDigitalWellbeing {
  totals: PlannerDigitalWellbeingTotals;
  segments: PlannerDigitalWellbeingSegment[];
  top_distractions: Array<{
    domain: string | null;
    platform: string | null;
    app_package: string | null;
    active_seconds: number;
    top_titles: string[];
  }>;
  focus_block_compliance: Array<{
    block_start: string;
    block_end: string;
    distraction_seconds: number;
    opens_during_block: number;
    top_domain: string | null;
  }>;
}
```

Then extend `DayPlan`:

```ts
export interface DayPlan {
  date: string;
  scheduled_blocks: PlannerTimeBlock[];
  gcal_events: GCalEvent[];
  unscheduled_tasks: PlannerTaskSummary[];
  guidelines: GuidelineProgress[];
  digital_wellbeing: PlannerDigitalWellbeing;
}
```

- [ ] **Step 4: Add the render-only overlay component and mount it in `TimeGrid`**

Create `frontend/src/components/PlannerDistractionOverlay.tsx`:

```tsx
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import type { PlannerDigitalWellbeingSegment } from "../types/api";

export function PlannerDistractionOverlay({
  segments,
}: {
  segments: PlannerDigitalWellbeingSegment[];
}) {
  return (
    <div
      data-testid="planner-distraction-overlay"
      className="pointer-events-none absolute inset-0 z-0"
    >
      {segments.map((segment) => {
        const top = timeToPixel(segment.start);
        const height = Math.max(timeToPixel(segment.end) - top, MIN_TIME_BLOCK_HEIGHT_PX / 2);
        return (
          <div
            key={`${segment.start}-${segment.label}`}
            data-testid="planner-distraction-band"
            className="absolute left-[52px] right-2 rounded-md border border-accent-gold/20 bg-accent-gold/10 px-2 py-1 text-[10px] text-text-muted"
            style={{ top, height }}
          >
            {segment.label} · {segment.opens} opens · {segment.active_minutes}m
          </div>
        );
      })}
    </div>
  );
}
```

Then in `frontend/src/components/TimeGrid.tsx`, add a prop and mount the layer before scheduled blocks:

```tsx
import { PlannerDistractionOverlay } from "./PlannerDistractionOverlay";

interface Props {
  scheduledBlocks: PlannerTimeBlock[];
  gcalEvents: GCalEvent[];
  digitalWellbeing?: DayPlan["digital_wellbeing"];
  selectedDate: string;
  // existing props...
}

{digitalWellbeing && (
  <PlannerDistractionOverlay segments={digitalWellbeing.segments} />
)}
```

- [ ] **Step 5: Re-run the overlay test**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/components/PlannerDistractionOverlay.test.tsx
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/components/PlannerDistractionOverlay.tsx frontend/src/components/TimeGrid.tsx frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx
git commit -m "feat: render planner distraction overlay"
```

### Task 4: Add The Permanent Rail Card And Wire Planner End-To-End

**Files:**
- Add: `frontend/src/components/DigitalWellbeingRailCard.tsx`
- Modify: `frontend/src/components/ReasoningRail.tsx`
- Modify: `frontend/src/pages/Planner.tsx`
- Modify: `frontend/src/__tests__/pages/Planner.test.tsx`
- Add: `frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx`

**Interfaces:**
- Consumes: `DayPlan["digital_wellbeing"]`
- Produces: `<DigitalWellbeingRailCard digitalWellbeing={...} />`
- Produces: `ReasoningRail` prop `digitalWellbeing?: DayPlan["digital_wellbeing"]`

- [ ] **Step 1: Write the failing rail card tests**

Create `frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { DigitalWellbeingRailCard } from "../../components/DigitalWellbeingRailCard";

describe("DigitalWellbeingRailCard", () => {
  it("shows totals and ranked culprits", () => {
    render(
      <DigitalWellbeingRailCard
        digitalWellbeing={{
          totals: { lost_minutes: 47, opens: 12 },
          segments: [],
          top_distractions: [
            { domain: "x.com", platform: "web", app_package: null, active_seconds: 1080, top_titles: [] },
          ],
          focus_block_compliance: [],
        }}
      />,
    );

    expect(screen.getByText("Digital Wellbeing")).toBeInTheDocument();
    expect(screen.getByText("47m")).toBeInTheDocument();
    expect(screen.getByText(/12 opens/i)).toBeInTheDocument();
    expect(screen.getByText("x.com")).toBeInTheDocument();
  });

  it("shows the empty state when there is no distraction data", () => {
    render(
      <DigitalWellbeingRailCard
        digitalWellbeing={{
          totals: { lost_minutes: 0, opens: 0 },
          segments: [],
          top_distractions: [],
          focus_block_compliance: [],
        }}
      />,
    );

    expect(screen.getByText(/No distraction data yet/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run the rail card and planner wiring tests to confirm they fail**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/components/DigitalWellbeingRailCard.test.tsx src/__tests__/pages/Planner.test.tsx
```

Expected: FAIL because the card and props do not exist.

- [ ] **Step 3: Add the rail card and keep it always visible**

Create `frontend/src/components/DigitalWellbeingRailCard.tsx`:

```tsx
import type { PlannerDigitalWellbeing } from "../types/api";

function minutesLabel(minutes: number): string {
  return minutes < 60 ? `${minutes}m` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function DigitalWellbeingRailCard({
  digitalWellbeing,
}: {
  digitalWellbeing: PlannerDigitalWellbeing;
}) {
  const isEmpty =
    digitalWellbeing.totals.lost_minutes === 0 &&
    digitalWellbeing.totals.opens === 0 &&
    digitalWellbeing.top_distractions.length === 0;

  return (
    <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
      <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">Jarvis</div>
      <h3 className="font-serif text-lg text-text-primary">Digital Wellbeing</h3>
      {isEmpty ? (
        <p className="mt-2 text-[11px] text-text-muted">No distraction data yet.</p>
      ) : (
        <>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="font-serif text-2xl text-text-primary">
              {minutesLabel(digitalWellbeing.totals.lost_minutes)}
            </span>
            <span className="text-[11px] text-text-muted">
              {digitalWellbeing.totals.opens} opens
            </span>
          </div>
          {digitalWellbeing.top_distractions.slice(0, 4).map((item) => (
            <div key={`${item.domain}-${item.app_package}`} className="mt-3 text-[11px] text-text-primary">
              {item.domain ?? item.app_package ?? "Unknown source"}
            </div>
          ))}
        </>
      )}
    </section>
  );
}
```

Then modify `frontend/src/components/ReasoningRail.tsx`:

```tsx
import type { DayPlan, GuidelineProgress, PlannerTaskSummary, ProposedDayPlan } from "../types/api";
import { DigitalWellbeingRailCard } from "./DigitalWellbeingRailCard";

interface Props {
  guidelines: GuidelineProgress[];
  digitalWellbeing?: DayPlan["digital_wellbeing"];
  // existing props...
}

{digitalWellbeing && <DigitalWellbeingRailCard digitalWellbeing={digitalWellbeing} />}
```

Keep the proposal and idle reasoning branches below the wellbeing card.

- [ ] **Step 4: Wire the planner page and update page tests**

In `frontend/src/pages/Planner.tsx`, pass the new prop through:

```tsx
<TimeGrid
  scheduledBlocks={filteredScheduledBlocks}
  gcalEvents={dayPlan.gcal_events}
  digitalWellbeing={dayPlan.digital_wellbeing}
  selectedDate={selectedDate}
  // existing props...
/>

<ReasoningRail
  guidelines={dayPlan.guidelines}
  digitalWellbeing={dayPlan.digital_wellbeing}
  proposal={proposal}
  // existing props...
/>
```

In `frontend/src/__tests__/pages/Planner.test.tsx`, extend the mocks:

```tsx
vi.mock("../../components/ReasoningRail", () => ({
  ReasoningRail: ({ digitalWellbeing }: { digitalWellbeing?: { totals: { opens: number } } }) => (
    <div data-testid="reasoning-rail" data-opens={digitalWellbeing?.totals.opens ?? -1} />
  ),
}));
```

And include `digital_wellbeing` in the mocked `dayPlan`:

```tsx
digital_wellbeing: {
  totals: { lost_minutes: 47, opens: 12 },
  segments: [],
  top_distractions: [],
  focus_block_compliance: [],
},
```

Then assert the prop wiring:

```tsx
expect(screen.getByTestId("reasoning-rail")).toHaveAttribute("data-opens", "12");
```

- [ ] **Step 5: Run the focused frontend tests and lint**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/components/PlannerDistractionOverlay.test.tsx src/__tests__/components/DigitalWellbeingRailCard.test.tsx src/__tests__/pages/Planner.test.tsx
cd frontend && npm run lint
```

Expected: PASS.

- [ ] **Step 6: Browser-verify the planner**

Run:

```bash
cd backend && uv run uvicorn app.main:app --reload
cd frontend && npm run dev
```

Verify on `/planner`:

- selected day with no wellbeing data shows empty rail card and no bands
- selected day with distraction data outside blocks shows bands in open grid time
- selected day with distraction data overlapping a `focus` or `task` block shows both the planner-wide band and the existing block `RealityOverlay`
- AI proposal present still leaves the wellbeing card visible at the top of the rail

- [ ] **Step 7: Commit**

```bash
git add frontend/src/components/DigitalWellbeingRailCard.tsx frontend/src/components/ReasoningRail.tsx frontend/src/pages/Planner.tsx frontend/src/__tests__/pages/Planner.test.tsx frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx
git commit -m "feat: show digital wellbeing on planner"
```
