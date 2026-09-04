# Workout movement heatmap — readability redesign

**Date:** 2026-05-17
**Status:** Design — stub (awaiting brainstorm)
**Owner:** Aasish

## 1 · Problem

The "Movement" heatmap on `/fitness` (`frontend/src/components/WorkoutHeatmap.tsx`) renders ~7 weeks of squares with **zero labels**: no day-of-week column, no month strip, no intensity legend, no hover tooltip showing date/duration. With or without data, the grid reads as decorative texture rather than information. User feedback (`2026-05-17`): *"the movement graph is not very readable, can we do better?"*

Reproduced locally: see `~/.dev-browser/tmp/fitness-populated.png` — bottom of the page, identical-color squares with no orientation cues.

## 2 · Goals

A user glancing at the heatmap can answer:
- which day of the week each row represents (or column, depending on orientation)
- which month each column band corresponds to
- what the color intensity means (rest day vs. light vs. heavy workout)
- on hover, the exact `{date, workout_type, duration_min, kcal_burned}` for that cell

## 3 · Non-goals

- No backend schema changes — `PhysicalFitnessLog` already carries everything needed.
- No streak/consistency overlays — that's a different feature.

## 4 · Open questions

- Match GitHub's contribution-graph idiom (cols = weeks, 7 rows for days) or a calendar-month grid? Different idioms read differently for fitness data.
- Color scale: monotone (intensity-only) vs. categorical (by workout type)?
- Clickable cells → drill into that day, or read-only?

## 5 · Next step

Brainstorm + sketch session. This is design-led — likely benefits from `/gsd:sketch` or paper-desktop mockups before code.
