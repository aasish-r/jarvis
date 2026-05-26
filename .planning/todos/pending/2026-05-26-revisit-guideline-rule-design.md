---
created: 2026-05-26T04:33:49Z
title: Revisit guideline and rule design — current model is too limiting
area: guidelines
schedule_after: Phase 10 (Planner Page UI — Manual Mode)
files:
  - backend/app/domains/guidelines/models.py
  - backend/app/domains/guidelines/schemas.py
  - backend/app/domains/guidelines/service.py
  - backend/app/domains/guidelines/router.py
  - frontend/src/components/GuidelineModal.tsx
  - backend/app/domains/planner/compute_day.py
---

## Problem

The Phase 7 Guidelines domain shipped with two narrow shapes:

1. **Time-budget guidelines** — `category + target_minutes + period + dow_mask`
2. **Rule guidelines** — a fixed enum of types: `no_meetings_before`, `no_meetings_after`, `protect_block`, each with hardcoded parameter shapes

This is too limiting in practice. Anything that doesn't fit one of those four molds can't
be expressed today — e.g. "no deep work after sunset", "max 2 meetings per day",
"always have lunch between X and Y", "buffer N minutes between blocks", category-aware
budgets ("focus AND meetings combined ≤ 6h"), conditional rules ("if I slept <7h, no
workouts before 10am"), or anything that crosses domains (sleep, wellbeing, nutrition).

The rigid enum also forces the AI day planner (Phase 11) and the Telegram replan
dispatcher (Phase 12) to consume a constraint surface that won't grow with the user.
We'll be hardening downstream consumers against a model that's already known-too-narrow.

## Solution

TBD — to be designed AFTER Phase 10 (Planner Page Manual Mode) lands and the manual-mode
constraint UX has had real-world contact. Sketch directions to consider during
discuss-phase later:

- A more general predicate / DSL shape (condition → constraint) that subsumes the four
  current rule types as special cases
- Cross-domain triggers (sleep, wellbeing, nutrition) as first-class inputs
- Soft-vs-hard remains, but hard becomes a property of the predicate, not the rule type
- Migration path for existing time-budget and rule rows so completed Phase 7 work isn't
  thrown away
- Consider doing this redesign BEFORE Phase 11 (AI Day Planner) so the validator
  post-pass and AI prompt aren't built against the narrow model

Schedule a `discuss-phase` for this redesign once Phase 10 ships.
