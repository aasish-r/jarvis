---
title: TRACKING.md vs .planning/ — forward roadmap fork
date: 2026-05-21
context: Discovered during /gsd:explore session 2026-05-21
status: deferred reconciliation
---

# Roadmap source-of-truth fork

## What's forked

**`docs/TRACKING.md`** is the user's authoritative forward roadmap. It contains:
- Phases 3, 3.5, 4, 5, 6, 7 with detailed scope, open questions, dependencies
- Design Decisions Log (28 entries)
- "What's Built" tables (backend + frontend)
- Original Components vision

**`.planning/ROADMAP.md`** only contains:
- v1.0 Calorie Editor (shipped)
- (v1.5 wellbeing was backfilled to MILESTONES.md but not added as phases)

So `.planning/ROADMAP.md` is empty of forward-looking content while TRACKING.md has it all.

## Why this happened

The wellbeing v1.5 work was built in fast-mode against `docs/superpowers/` specs/plans, not the `.planning/` lifecycle. The original Phase 3+ TRACKING.md plan predates the GSD `.planning/` adoption; the user maintains TRACKING.md as a personal hand-curated roadmap and uses `.planning/` per-milestone as scoped slices of it.

This is fine in principle — TRACKING.md = vision-level, .planning/ = execution-level. The fork only becomes a problem if `/gsd:` workflows assume `.planning/ROADMAP.md` is authoritative for future work.

## Why we're not reconciling now

The user explicitly chose "reconcile later" during /gsd:explore on 2026-05-21:
- Reconciliation would add ~15 min to a session already pivoting scope
- The next milestone (Daily Planner) is large enough on its own
- /gsd:new-milestone can read TRACKING.md as background context for now

## When to reconcile

**Trigger:** when the Daily Planner milestone closes successfully.

**Action options:**

1. **Sync TRACKING → ROADMAP**: rewrite `.planning/ROADMAP.md` to reflect TRACKING.md's forward phases. Mark TRACKING.md as deprecated, point at `.planning/`.
2. **Sync ROADMAP → TRACKING**: keep TRACKING.md as the vision doc and have `.planning/ROADMAP.md` only ever hold the *current milestone's* phases.
3. **Bidirectional**: keep both, with a clear "TRACKING = vision, ROADMAP = current execution" header on each.

Option 3 is probably right but defer the choice until after the planner milestone is done — by then we'll know more about how the user actually uses each.

## Risk of leaving the fork

Low. `/gsd:new-milestone` reads PROJECT.md (which now has v1.5 + an honest "Seeds for next milestone" pointer to TRACKING.md-tier content) and questions the user about scope. The user is aware of both docs. The fork doesn't cause confusion *for them*, only for future GSD workflows that don't know to check TRACKING.md.

Mitigation in the meantime: any new milestone notes (like `next-milestone-daily-planner.md`) explicitly cite TRACKING.md sections they pull from, so context is preserved.
