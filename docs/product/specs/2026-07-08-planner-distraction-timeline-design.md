# Planner Distraction Timeline

**Date:** 2026-07-08
**Status:** Draft for review
**Scope:** Refine the planner's grid overlay so distraction sessions read as a calm timeline instead of a noisy label stack

## Goal

Make the planner's distraction layer in the center grid readable at a glance.

The grid should answer two questions without turning into an analytics panel:

1. **When** did distraction happen on the selected day?
2. **How long** did each distraction last?

The user explicitly does **not** want app/domain identity in the grid overlay. The planner grid is only for presence and duration; more detailed attribution belongs on the mental health page and in the selected-day summary card.

## Relationship To Existing Work

This is a presentation-only follow-up to [Planner Day-Wide Digital Wellbeing](./2026-07-04-planner-daywide-digital-wellbeing-design.md).

- That spec owns the selected-day `digital_wellbeing` payload and the right-rail summary card.
- This spec only changes the rendering of `digital_wellbeing.segments` inside `frontend/src/components/PlannerDistractionOverlay.tsx`.
- `DigitalWellbeingRailCard` stays unchanged.

## Approved Direction

Use the existing distraction sessions as the visual unit.

- Keep the existing normalized session segments.
- Short sessions render as anonymous ticks or dots.
- Longer sessions render as compact blocks.
- No labels, icons, counts, or durations in the grid overlay.
- No new grouping, filtering, or analytics step in the frontend.
- No right-rail changes in this spec.

This matches the existing focus-block visual language without copying its internal semantics.

## Non-Goals

- No 15-minute bucket aggregation.
- No app/domain labels in the grid overlay.
- No hover tooltips or click targets.
- No edit, drag, or resize behavior.
- No new planner route, tab, or dashboard.
- No backend schema or API changes.
- No changes to the right-rail Digital Wellbeing card.
- No changes to the mental health page.

## UX Summary

### 1. Raw sessions remain the input

The planner continues to consume the selected day's normalized distraction segments from `digital_wellbeing.segments`.

Each segment already has:

- `start`
- `end`
- `active_minutes`
- `opens`
- `category`
- `label`

The grid overlay should treat the segment as anonymous. `label` stays in the shared payload, but it is not rendered here.

### 2. Two visual tiers only

Tiering uses `active_minutes`:

- **Short session**: under 5 minutes, render as a tick or dot
- **Long session**: 5 minutes or longer, render as a compact block

Do not add additional tiers, buckets, or source groupings.

### 3. No text in the grid layer

The distraction overlay should not show:

- source labels
- app icons
- counts
- durations

The grid only communicates time position and relative length.

## Visual Direction

### Short sessions

Render short sessions as:

- a small vertical tick
- or a small dot if the available height is too small for a readable tick

The mark should be subtle and low-noise.
Do not stretch short sessions into the existing 24px block minimum; they should stay visibly small.

### Long sessions

Render long sessions as:

- a narrow rounded block
- using the existing warm planner distraction palette

The block should feel like a lightweight event, not a card.

For this tier only, keep the existing 24px minimum visible height from `frontend/src/lib/timeGrid.ts`, but do not round a 15-minute span up to a 30-minute slab.

### Relationship to focus blocks

Use the existing focus-block visual language as the reference point:

- compact
- inline on the timeline
- visually calm

Distraction marks should be quieter than focus blocks.

## Data Flow

- The frontend continues to consume the existing `DayPlan.digital_wellbeing` payload.
- No additional fetch is needed.
- No frontend regrouping step is needed.
- The overlay renders the segments exactly as provided, with only the visual tier changing.

## Frontend Changes

### `PlannerDistractionOverlay`

Update the overlay component so it branches on duration instead of always rendering a text band.

Responsibilities:

- position each segment using the existing time-to-pixel mapping
- choose tick/dot vs. block based on duration
- keep the overlay pointer-safe
- keep the markup minimal
- avoid rendering any text nodes inside the grid overlay

Implementation guardrails:

- Reuse the existing `timeToPixel()` helper.
- Keep short-session markup separate from long-session block markup so the small tier does not inherit padding meant for labeled bands.
- The grid overlay should return `null` when `segments.length === 0`; the rail card continues to own the empty-state copy.

### Visual ordering

Keep the distraction layer:

- behind scheduled planner blocks
- above the empty grid background

If segments overlap, keep them in the same single overlay lane. A tiny horizontal inset between neighboring rendered elements is acceptable, but do not introduce stacked labels, extra rows, or a multi-column packing algorithm.

### Minimum height / visibility

Very short sessions still need to be visible.

If the time span would collapse visually:

- short tier: render the smallest readable tick or dot
- long tier: clamp to the existing 24px minimum block height

## Edge Cases

- Overlapping distraction sessions should not explode into labels or stacked text.
- Very short sessions should remain visible even when the calculated height is tiny.
- Long sessions that span a larger portion of the day should still be compact, not full-detail cards.
- Dense days should stay calm even if the underlying data is messy.
- The overlay should never block slot creation or block dragging.

## Acceptance Criteria

1. Short distraction sessions render as small ticks or dots.
2. Long distraction sessions render as compact blocks.
3. No distraction labels, icons, counts, or durations appear in the planner grid layer.
4. The planner remains readable when there are many distraction sessions close together.
5. The existing focus-block visual language still feels like the reference point, but distraction marks remain quieter.
6. The overlay never intercepts drag-to-create, block drag, resize, or block editing.
7. The right-rail Digital Wellbeing card continues to render unchanged.
8. The mental health page remains the place for source-level distraction analysis.

## Verification

Keep verification minimal and focused:

- frontend component test for `frontend/src/components/PlannerDistractionOverlay.tsx` covering short-vs-long rendering and no text content
- frontend component or planner integration test covering overlap/density behavior and `pointer-events-none`
- browser verification on `/planner` for no-data and dense-data cases

## Implementation Notes

- Prefer extending the existing overlay component rather than adding a second distraction layer.
- Keep the diff local to `PlannerDistractionOverlay` and its tests.
- Leave `frontend/src/components/DigitalWellbeingRailCard.tsx` untouched.
- Do not add a new backend read path for this spec.
- Leave the right-rail summary card for the broader day-wide wellbeing spec.
