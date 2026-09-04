# Fitness charts — tooltips, axes, legibility

**Date:** 2026-05-17
**Status:** Design — stub (awaiting brainstorm)
**Owner:** Aasish
**Related:** [2026-05-16-kcal-chart-redesign-design.md](2026-05-16-kcal-chart-redesign-design.md) (background on the current diet/deficit two-chart split)

## 1 · Problem

`/fitness` renders four charts (`WeightChart`, `DietChart`, `DeficitChart`, `WorkoutHeatmap`). On `2026-05-17` user reported the diet and deficit charts in particular have no tooltips, no x-axis day labels, no y-axis kcal scale, no legend keys beyond static caption text. With one day of data, a single bar floats in space — the user can't tell what value it represents or what reference line means.

Reproduced locally: see `~/.dev-browser/tmp/fitness-populated.png` — a single dark bar at the right of `DietChart` with no scale, and a single gold bar in `DeficitChart` without a reference axis.

## 2 · Goals

- A first-time reader can answer "what was the kcal value for that bar?" without clicking through to a meal list.
- Day-of-week labels visible on the x-axis (M T W T F S S over 7d view).
- A y-axis scale (or per-bar value labels) makes the magnitude legible.
- Hover tooltip on each bar showing `{date, value, breakdown}`.
- Match existing typography tokens (Fraunces / Inter, warm palette) — no new chart libraries unless the existing one (recharts? raw SVG?) genuinely can't deliver tooltips cheaply.

## 3 · Non-goals

- No redesign of the diet/deficit chart concept — that was just decided in the kcal-chart-redesign spec. This is a legibility pass on top.
- No changes to `WorkoutHeatmap` or `WeightChart` — those are tracked in their own specs.

## 4 · Open questions

- Audit how each chart is implemented today (`DietChart.tsx`, `DeficitChart.tsx`) — raw SVG or a chart library?
- If raw SVG, is it cheaper to add minimal axis/tooltip primitives or migrate to recharts/visx?
- Tooltip behavior on touch devices.

## 5 · Next step

Brainstorm session before writing the implementation plan. This stub captures intent only.
