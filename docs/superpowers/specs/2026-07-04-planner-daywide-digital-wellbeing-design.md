# Planner Day-Wide Digital Wellbeing

**Date:** 2026-07-04
**Status:** Draft for review
**Scope:** Extend the planner with day-wide distraction visibility and a permanent aggregate rail card

## Goal

Show digital wellbeing distraction data directly on the existing daily planner even when no focus session is currently in progress.

The planner should answer two questions at a glance:

1. **When** during the day did distractions happen, including outside planned focus blocks?
2. **How much** time and how many opens were lost to those sources overall?

This is intentionally a planner enhancement, not a new analytics dashboard. The center grid remains the primary surface for scheduling and review.

## Relationship To Existing Work

This spec builds on the approved [planner reality overlay sibling spec](./2026-07-03-planner-reality-overlay-design.md).

- The **existing per-block `RealityOverlay`** stays as the detailed signal for `focus` and `task` blocks.
- This spec adds a **day-wide distraction layer** across the planner grid.
- This spec also adds a **permanent Digital Wellbeing card** to the right rail.

The two features should use the same underlying wellbeing read path and the same label normalization rules.

## Approved Direction

Use the planner's existing three-column layout:

- `TaskRail` on the left stays unchanged.
- `TimeGrid` in the center gains a **read-only distraction overlay layer** for the selected day.
- `ReasoningRail` on the right always starts with a **Digital Wellbeing** card.

This follows the approved "A. Grid-First Overlay" direction from the brainstorm:

- Keep the planner readable and schedule-first.
- Reuse the current warm planner visual language.
- Avoid turning the planner into a separate dashboard page.

## Non-Goals

- No new route or tab.
- No new drag, hover, or editing interaction for distraction data.
- No replacement of the current `RealityOverlay`.
- No historical trend dashboard beyond what fits in a compact planner rail card.
- No new ingestion pipeline.
- No planner behavior changes for slot creation, dragging, editing, AI accept/reject, or session lifecycle.

## UX Summary

### 1. Day-wide distraction bands in the grid

Render distraction events for the selected planner day directly in the center time grid, even when they occur:

- outside scheduled focus/task blocks
- between blocks
- when no block exists at all

These appear as subtle warm bands aligned to the same vertical time scale as planner slots.

Rules:

- They sit **behind `GridBlock`s** and **above the empty slot background**.
- They are **informational only** and never capture pointer events.
- They should remain legible without visually overpowering scheduled blocks.
- Very short events still render with a visible minimum height that matches the existing 15-minute visual rhythm.

### 2. Existing block-level overlay remains

If a `focus` or `task` block already has `reality` data, the current in-block `RealityOverlay` still renders.

This means:

- the planner-wide layer answers "what happened across the whole day?"
- the block overlay answers "what happened inside this specific planned block?"

When both appear in the same time range, the block overlay is the more specific signal and should remain visually dominant.

### 3. Permanent right-rail wellbeing card

The `ReasoningRail` always begins with a compact `Digital Wellbeing` card.

It does **not** disappear when an AI proposal exists.

Instead:

- wellbeing card at the top
- AI proposal / reasoning content below it when present
- guideline section remains at the bottom as it works today

The card contains:

- total time lost for the selected day
- total number of opens for the selected day
- ranked top culprits with label, open count, and active minutes
- compact focus-block compliance summary such as `clean` or `23m lost`

## Data Model Direction

Reuse the existing wellbeing domain boundary instead of creating a planner-specific subsystem.

The current aggregate response already provides useful pieces:

- `top_distractions`
- `by_hour`
- `focus_block_compliance`

What is missing for the planner grid is a **selected-day event segment list** suitable for rendering time-positioned bands.

### New read shape needed

Add a day-level wellbeing payload for planner use that includes a normalized list of distraction segments:

```json
{
  "segments": [
    {
      "start": "2026-07-04T10:02:00+05:30",
      "end": "2026-07-04T10:09:00+05:30",
      "label": "X",
      "opens": 3,
      "active_minutes": 7,
      "category": "social",
      "overlaps_planned_focus": false
    }
  ]
}
```

Minimum required fields:

- `start`
- `end`
- `label`
- `opens`
- `active_minutes`
- `category`
- `overlaps_planned_focus`

The payload should be for **one selected day only**, not a reusable analytics feed.

## Backend Direction

### Reuse existing source of truth

The planner should continue reading through the wellbeing service boundary. Do not let the planner join wellbeing tables directly.

The simplest lazy path is:

1. extend the existing wellbeing summary/service layer with a day-segment helper
2. attach that data to the planner day read, or expose it through one adjacent read endpoint if that wires more cleanly

Preferred shape:

- keep planner on one fetch if practical
- add a `digital_wellbeing` block to the planner day response for the selected date

Example:

```json
{
  "digital_wellbeing": {
    "totals": {
      "lost_minutes": 47,
      "opens": 12
    },
    "segments": [],
    "top_distractions": [],
    "focus_block_compliance": []
  }
}
```

### Label normalization

The rail card and grid bands must use the same normalized labels.

Existing merged-source behavior should remain intact, especially:

- `youtube.com`
- Android YouTube package

These should remain one logical source in aggregates and card display.

### Selected-date behavior

The selected planner date is the source of truth.

This must work for:

- today
- past days

Future days should return no distraction segments and empty or zeroed aggregates.

## Frontend Direction

### `TimeGrid`

Add a new overlay layer to `TimeGrid.tsx`.

Responsibilities:

- receive the selected-day distraction segments
- position each segment with the existing `timeToPixel` mapping
- render them as soft, warm, read-only bands

Rendering rules:

- start position uses segment `start`
- height derives from `end - start`
- minimum visible height should preserve 15-minute readability
- no click handlers
- `pointer-events: none`

The layer should be inserted so that:

- empty grid background stays behind it
- distraction bands sit beneath scheduled blocks
- scheduled blocks and block editors remain fully usable

### `ReasoningRail`

Add a permanent top card to `ReasoningRail.tsx`.

Responsibilities:

- show totals for selected-day lost time and opens
- show ranked top culprits with minutes and open counts
- show compact focus-block compliance summary
- remain visible whether or not an AI proposal exists

If there is no wellbeing data, render a muted empty state such as:

`No distraction data yet.`

### Visual language

Stay inside the current warm Jarvis planner styling:

- subtle borders
- warm amber/orange distraction accents
- low-contrast fills
- compact serif/sans mix already used in planner and fitness surfaces

Do not introduce new charting components or a new dashboard aesthetic.

## Edge Cases

### No wellbeing data

- No grid bands
- Rail card shows empty state
- Planner otherwise behaves exactly as today

### Wellbeing data exists but no planner blocks

- Grid bands still render
- Rail card still shows totals and top culprits
- Focus-block compliance section can be empty or omitted

### Overlap with scheduled focus/task blocks

- Day-wide band may visually coexist with a scheduled block in the same time range
- Existing `RealityOverlay` remains the detailed signal inside qualifying blocks

### Very short distraction events

- Must still be visible
- Do not visually clamp them to a fake 30-minute slot height

### AI proposal active

- Wellbeing card remains at top of rail
- Proposal content renders below it

## Acceptance Criteria

1. The planner shows day-wide distraction bands for the selected day even when no focus session is in progress.
2. Distraction bands render for events outside planned blocks and between blocks.
3. Existing block-level `RealityOverlay` behavior continues unchanged for qualifying blocks.
4. The right rail always shows a Digital Wellbeing card for the selected day.
5. The rail card continues to appear when an AI proposal exists.
6. The planner remains fully editable; distraction bands do not interfere with drag-to-create, block drag, resize, or block editing.
7. Selected past dates show their own distraction data instead of today's.
8. Equivalent sources such as web and Android YouTube remain merged in aggregate display.

## Verification

Keep verification minimal and focused:

- backend test for day-level segment shaping and overlap tagging
- frontend component test for `TimeGrid` band positioning and non-interactive rendering
- frontend component test for permanent `ReasoningRail` wellbeing card behavior with and without proposal content
- browser verification on `/planner` for:
  - no wellbeing data
  - distraction data outside planner blocks
  - distraction data overlapping a focus/task block

## Implementation Notes

- Prefer extending existing types over introducing new planner-only abstractions.
- Keep the diff local to planner read data, `TimeGrid`, and `ReasoningRail`.
- Do not add a second fetch if the planner day response can cheaply carry this data.
- If the payload shape needs one new nested object, keep it under `digital_wellbeing` rather than scattering fields across top level response types.
