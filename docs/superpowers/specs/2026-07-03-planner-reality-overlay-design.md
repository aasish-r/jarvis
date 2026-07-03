# Planner Reality Overlay

**Date:** 2026-07-03
**Status:** Approved design — parked for separate implementation
**Scope:** Piece 1 of the broader "focus & reality" initiative (see sibling specs for Pieces 2–5)

## Goal

Show, on the existing daily planner grid, where the user's attention actually went during each focus/task block — app opens, sustained slips, and a time-lost summary — so the user can clearly see where their day went. This is the foundation for trend observation later.

The user's stated principle, which drives the entire design:

> Even though little time may be wasted each time we open an app, the *fact* that we are opening it is not good. The rupture is the cost, not the seconds.

So the overlay must encode **two independent signals**:
1. **Frequency** — how many times focus was ruptured (regardless of duration).
2. **Duration** — how much time was actually lost to sustained slips.

These must never compete for the same visual space.

## Approved Direction

Render reality **inline, inside each existing `GridBlock`** for `focus`/`task` blocks (Option A from the brainstorm). Planned blocks keep their current look; reality layers on top. No separate column, no background heatmap.

### Visual rules (locked)

| Signal | Encoding | Threshold |
|---|---|---|
| An app open | **One tick** — a thin vertical mark along the block's top edge | every open, equal weight |
| A sustained slip | **Diagonal stripes** over the time window | open ≥ 5 min |
| A short rupture | Tick only (no stripe) | open < 5 min |
| Focused time | Darker fill of the block background | remaining time |

No small/tall tick split. Every open is one tick of identical weight.

### Summary panel (locked: Option 2 — expanded, always shown)

A chip pinned to the **right end of every qualifying block**, always visible (no hover-collapse, even on short blocks):

```
┌─────────────┐
│ TIME LOST   │
│ 26 min      │
│ ─────────── │
│ ruptures(8) │
│ · small <5m │ 6·6m
│ · big  ≥5m  │ 2·20m
└─────────────┘
```

- **Total** time lost and **total opens** as the headline.
- A split into **small** (<5 min: count · minutes) and **big** (≥5 min: count · minutes).
- Color key: small ruptures use the orange dot; big slips use the darker square.

The user confirmed there is room even on short blocks because blocks have explicit width (the grid column is wide); the panel sits inside the block's right edge. Implementer should verify the panel does not overlap the block title text on the narrowest real-world block width — if it does, shrink the panel's label text rather than collapsing it to hover.

## Non-Goals

- **No per-session feedback capture here** — that is Piece 2 (sibling spec).
- **No status lifecycle changes** (`planned`/`cancelled`/`done`) — Piece 2.
- **No notifications, nudges, or replan flows** — Pieces 3 & 4.
- **No re-imagining of the mental dashboard** — Piece 5.
- **No trend/aggregation views** in this spec — only the single-day overlay. Trends are a later piece.
- **No heatmap / "day review" mode** (brainstorm Option C). Parked — possible future toggle.
- **No editing of reality data.** Reality is observed, not user-editable.

## Data Sources (already exist — no new ingestion needed)

Reality data already flows into the backend via the wellbeing domain:

- **`WellbeingEvent`** (`backend/app/domains/wellbeing/models.py:34`) — one row per observed foreground/tab event. Carries `event_type` (e.g. `tab_focused`), `domain`, `app_package`, `platform`, `occurred_at`. Indexed on `(user_id, occurred_at)`.
- **Ingested** from the Android app (`mobile/android-wellbeing-app/`) via `UsageStatsManager`, and from the Chrome extension (`extension/`), both POSTing to `/api/wellbeing/events`.

The raw per-open timestamps **already exist**. Today `_focus_block_compliance` (`backend/app/domains/wellbeing/service.py:161`) *aggregates them away* into per-block counts (`opens_during_block`, `distraction_seconds`). The main backend task here is to **stop aggregating** and expose per-open records for a block instead.

The "open" definition in use today counts `event_type == "tab_focused"` (service.py:198). The implementer should confirm whether Android `UsageStatsManager` foreground events map to the same `event_type` or a different one, and normalise so that one row = one user-perceived app open across both platforms.

## Backend Changes

### New boundary: per-open records for a day's focus blocks

Add a function (suggested home: `backend/app/domains/mental/service.py`, beside `get_focus_dashboard`) — e.g. `get_reality_overlay(db, user_id, day) -> list[RealityBlock]` — that, for each `focus`/`task` `TimeBlock` on the given day:

1. Loads the raw `WellbeingEvent` rows whose `occurred_at` falls within the block window (same query shape as `_focus_block_compliance`, but **do not aggregate away** the per-event data).
2. For each open event, computes its **sustained duration** — the active seconds attributable to that open within the block. Reuse `_compute_active_seconds` (`backend/app/domains/wellbeing/service.py`) so the duration definition matches the existing dashboard exactly.
3. Classifies each open as `small` (<5 min) or `big` (≥5 min) using that duration.
4. Emits, per block, a `RealityBlock` with:
   - `block_id` (the `TimeBlock.id`)
   - `opens: [{ at: datetime, label: str, duration_seconds: int, big: bool }]` — one entry per open, in time order. `label` is a display-friendly source name (domain or app package, resolved via the same `_source_label` helper the dashboard uses).
   - `small_count`, `small_seconds`, `big_count`, `big_seconds`
   - `total_lost_seconds`, `total_opens`
   - `focused_seconds` (planned − lost, floored at 0)

### Read endpoint

The simplest path is to **extend the planner's existing day read** rather than add a new endpoint: `GET /api/planner/day?date=` already returns `scheduled_blocks`. Add a `reality` field to each focus/task block in the `DayPlan` response (`compute_day.py` / `planner/schemas.py`), populated by calling `get_reality_overlay` for today (and past days). Future-dated blocks return `reality: null`.

Keep this read cheap: a single day has at most a handful of focus blocks, and each block query is already indexed. Cache invalidation is automatic because reality is read live from `WellbeingEvent`.

### Empty / missing-data behaviour

- **No wellbeing device paired / no events for the block** → `reality: null`. The grid renders the block as today (no overlay, no summary chip). This is *not* an error; absence of data should not look like failure.
- **Block in the future** → `reality: null`.
- **Block with zero opens** → `reality` present but `opens: []`, totals 0. Render the block with full focused fill and a summary chip showing `0m lost · 0 opens`. This is a valid, positive state — show it.

## Frontend Changes

### Where it renders

Inside `frontend/src/components/GridBlock.tsx`, gated on `block.reality` being present and `block.block_type ∈ {focus, task}`. Other block types (break/personal/meeting) never get the overlay even if reality data exists.

### Rendering rules

All positions are **relative to the block element**, not the grid — because the block is absolutely positioned and the overlay sits inside it.

1. **Focused fill.** A background layer covering the full block, semi-transparent darker shade of the existing block color, `z-index` below content.
2. **Stripes.** For each `big` open, a horizontal band positioned at `top = (open.at − block.start) / block.duration × block.height`, `height = open.duration_seconds / block.duration × block.height`. Diagonal stripe pattern over the focused fill. Clipped to the block.
3. **Ticks.** For **every** open (small and big alike), a 2px vertical mark at the top edge of the block, `left = (open.at − block.start) / block.duration × block.width`. Uniform height. Above content.
4. **Summary chip.** The Option 2 expanded panel, absolutely positioned to the block's top-right, always visible.
5. **Hover on a tick/stripe** → small tooltip: `label · {m}m {s}s` and the time. (Nice-to-have; not blocking.)

### Pixel math

Reuse the existing `frontend/src/lib/timeGrid.ts` helpers for any time→pixel conversion within the grid. For *intra-block* positioning (where a tick sits inside a block), compute the fraction of the block's own duration — do not call `timeToPixel`, which is grid-relative.

### Edge cases

- **Tick density**: a 2-hour block with 40 opens packs ticks ~6px apart at typical block widths. Ticks are 2px wide, so this is legible. If a pathological case overflows, do **not** switch to overflow-count — instead let ticks share columns (same `left`, slight vertical offset). Keep the always-visible summary as the authoritative count.
- **Open exactly at block boundary**: include opens where `block.start ≤ open.at < block.end`. An open `at == block.start` ticks at `left: 0`.
- **Open duration extends past block end**: clamp the stripe to the block's bottom edge. The portion outside the block is not this block's concern.
- **Block shorter than 30 min**: the summary chip still shows. Verify text fits; shrink labels if needed rather than collapsing.

## Acceptance Criteria

1. A `focus` or `task` block on a day with wellbeing data shows: focused fill, one tick per open, stripes over ≥5-min opens, and the expanded summary chip with correct total/small/big split.
2. A block with no data (future, or no device paired) renders exactly as it does today — no overlay, no chip.
3. A block with zero opens renders full focused fill and a `0m · 0 opens` chip.
4. The numbers in the summary chip match `get_focus_dashboard`'s per-block `opens` and `slipped_minutes` for the same day (they share the same underlying computation). This is the consistency invariant.
5. Adding the overlay does not regress the existing accept/reject AI-proposal flow, manual slot editing, or drag-and-drop.
6. `break`/`personal`/`meeting` blocks never show the overlay.

## Out of Scope — Pointers to Sibling Pieces

This is **Piece 1 of 5**. The other pieces (to be specced separately) build on this foundation:

- **Piece 2 — Session lifecycle & per-session feedback.** Adds `in_progress`/`done`/`missed` statuses and a `SessionFeedback` table (the "C" hybrid model) to capture focus quality, work done, what could improve.
- **Piece 3 — Pre-session nudge & dynamic replan.** Notification 5 min before session; if user wavers, capture the reason and hold a small conversation to nudge or replan. Requires new notification infra (web push + mobile FCM) and a conversation surface that does not exist yet.
- **Piece 4 — Post-session reflection ping.** Notification at session end to log feedback (feeds Piece 2).
- **Piece 5 — Re-imagined mental/focus dashboard.** Now that per-session data lives in Jarvis, redesign the Fitness→Mental tab around aggregates, trends, and suggestions instead of raw per-block figures.

Piece 1 is **independent** and can be built first: it only needs existing wellbeing data and the existing planner grid. Pieces 2–5 each depend on Piece 2's session model.
