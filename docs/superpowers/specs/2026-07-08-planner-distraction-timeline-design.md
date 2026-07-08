# Planner Distraction Timeline

**Date:** 2026-07-08
**Status:** Draft for review
**Scope:** Refine the planner's distraction overlay so raw distraction sessions read as a calm timeline instead of a noisy label stack

## Goal

Make the planner's distraction layer readable at a glance.

The planner should answer two questions without turning into an analytics panel:

1. **When** did distraction happen on the selected day?
2. **How long** did each distraction last?

The user explicitly does **not** want app/domain identity in this surface. The planner is only for presence and duration. More detailed attribution belongs on the mental health page.

## Approved Direction

Use the existing distraction sessions as the visual unit.

- Short sessions render as small ticks or dots on the timeline.
- Longer sessions render as compact blocks on the timeline.
- No labels.
- No icons.
- No per-app grouping in the planner layer.

This matches the existing focus-block visual language without copying its internal semantics.

## Non-Goals

- No 15-minute bucket aggregation.
- No app/domain labels in the planner distraction layer.
- No hover tooltips for distraction source.
- No edit, drag, or click behavior on distraction marks.
- No new analytics page in the planner.
- No changes to the mental health page in this spec.

## UX Summary

### 1. Raw distraction sessions remain the input

The planner should keep using the selected day's distraction segments as the source of truth.

Each segment already has:

- `start`
- `end`
- `active_minutes`
- `opens`
- `category`

That is enough for display.

### 2. Two visual tiers only

Use a simple duration threshold:

- **Short session**: under 5 minutes, render as a tiny tick or dot
- **Long session**: 5 minutes or longer, render as a compact block

This threshold applies to the whole segment, not to any windowing or bucket math.

### 3. No text in the distraction layer

The distraction layer should not show:

- source labels
- app icons
- counts
- durations

It should only show time position and approximate length.

The existing planner grid and focus blocks already carry enough semantic weight. Distractions should stay visually quieter than those blocks.

## Visual Direction

### Short sessions

Render short sessions as:

- a small vertical tick
- or a small dot if the available height is extremely small

The mark should be subtle and low-noise.

### Long sessions

Render long sessions as:

- a narrow rounded block
- using the same warm planner palette already used for the current distraction overlay

The block should read like a lightweight event, not a detailed card.

### Relationship to focus blocks

The reference point is the existing focus-block reality treatment:

- compact
- inline on the timeline
- visually calm

The distraction version should be even lighter:

- no overlay copy
- no source detail
- no extra information density

## Data Flow

### Current shape

The planner already receives selected-day digital wellbeing data with session segments.

This spec assumes the frontend continues to consume that shape and only changes rendering behavior.

### Rendering rule

For each segment:

- if `active_minutes < 5`, render as a tick/dot
- otherwise render as a compact block

No extra grouping step is needed.

## Frontend Changes

### `PlannerDistractionOverlay`

Update the overlay component so it branches on duration instead of always rendering a text band.

Responsibilities:

- position each segment using the existing time-to-pixel mapping
- choose tick/dot vs. block based on duration
- keep the overlay pointer-safe
- keep the markup minimal

### Visual ordering

Keep the distraction layer:

- behind scheduled planner blocks
- above the empty grid background

This preserves the existing planner hierarchy and avoids fighting the schedule view.

### Minimum height / visibility

Very short sessions still need to be visible.

If the time span would collapse visually, render the smallest readable tick/dot rather than an unreadable sliver.

## Edge Cases

- Overlapping distraction sessions should not explode into labels or stacked text.
- Very short sessions should remain visible even when the calculated height is tiny.
- Long sessions that span a larger portion of the day should still be compact, not full-detail cards.
- The current planner day should look cleaner even if the underlying distraction data is messy.

## Acceptance Criteria

1. Short distraction sessions render as small ticks or dots.
2. Long distraction sessions render as compact blocks.
3. No distraction labels or icons appear in the planner layer.
4. The planner remains readable when there are many distraction sessions close together.
5. The existing focus-block visual language still feels like the reference point, but distraction marks remain quieter.
6. The mental health page remains the place for source-level distraction analysis.

