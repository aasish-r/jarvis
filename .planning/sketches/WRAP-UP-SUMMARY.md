# Sketch Wrap-Up Summary

**Date:** 2026-05-22
**Sketches processed:** 3
**Design areas:** Page layout · Cards · Forms
**Skill output:** `./.claude/skills/sketch-findings-jarvis/`

## Included Sketches

| # | Name | Winner (Phase 7) | Future Target | Design Area |
|---|------|------------------|---------------|-------------|
| 001 | guidelines-page-layout | C — Single list + filter | D — C + AI prompt (backlog) | Page layout |
| 002 | guideline-card | A — Chips on side | — | Cards |
| 003 | guideline-modal | C — Split grid | D — AI primary + C fallback (backlog) | Forms |

## Excluded Sketches

None — all three sketches included, all variants preserved in source.

## Design Direction

The `/guidelines` page anchors in Jarvis's existing visual system: warm cream page,
white cards, gold accents, Fraunces serif titles at 22px, single 640px column. Phase 7
ships the **manual** entry path: filter-row list of kind-tagged cards, two-line card
with right-clustered dow chips + soft/hard pill, 640px split-grid modal opened
kind-locked.

## Key Decisions

- **Layout:** Single combined list with `All · Budgets · Rules` filter pill row (rejected stacked sections and split columns)
- **Cards:** Two-line with 3px `accent-red` left border for hard guidelines (ambient signal alongside the explicit click-to-toggle pill)
- **dow vocabulary:** Consistent 7-chip `MTWTFSS` pattern across both card (read-only 16px) and modal (tappable 32px with shortcuts row)
- **Modal:** Split-grid with left-column field-list for orientation; kind-locked at open time per CONTEXT.md D-11
- **Hard mode signaling:** Two layers — explicit pill (`accent-red` text on tinted bg) + ambient left-border accent on hard cards
- **Hard toggle switch:** `accent-red` when on (matches Jarvis's destructive/warning convention)

## Backlog Reference

`.planning/BACKLOG.md` → "Guidelines AI prompt entry"

The sketches preserve a future direction (variants D in 001 and 003) where free-text
AI prompt entry becomes the primary surface. This is deferred per CONTEXT.md D-17. The
canonical design is already validated and lives in this skill's `sources/` for whenever
the backlog item is promoted.

## Next Steps

- `/gsd:ui-phase 7` — generates `07-UI-SPEC.md`. The `sketch-findings-jarvis` skill
  will auto-load and supply the validated design direction.
- `/gsd:plan-phase 7` — once UI-SPEC is in place.
