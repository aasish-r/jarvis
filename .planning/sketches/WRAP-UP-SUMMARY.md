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

## Next Steps (Phase 7)

- `/gsd:ui-phase 7` — generates `07-UI-SPEC.md`. The `sketch-findings-jarvis` skill
  will auto-load and supply the validated design direction.
- `/gsd:plan-phase 7` — once UI-SPEC is in place.

---

## Phase 10 Wrap-Up (appended 2026-05-26)

**Sketches processed:** 3 (004, 005, 006)
**Design areas added:** Planner Layout · Planner Blocks · Planner Onboarding

### Included Sketches

| # | Name | Winner | Design Area |
|---|------|--------|-------------|
| 004 | planner-grid-layout | v3 · 3-column + urgency tiers + time budget | Planner Layout |
| 005 | block-styles | A · Card Style | Planner Blocks |
| 006 | empty-state | B v2 · Setup Steps + dismiss-all | Planner Onboarding |

### Key Decisions (Phase 10)

- **Layout:** Three-column (left 240px tasks + center flex grid + right 260px reasoning). Custom AppShell variant for `/planner` only.
- **Left rail:** Time budget capacity bar + Overdue/Today/Upcoming collapsible urgency sections. Task chips with priority, est. time, effort, due badges.
- **Grid:** 48px compact rows, 8am–10pm, 30-min snap, red now-line.
- **Blocks:** Card style — gold left-border tasks, gray GCal. Hover lift + shadow. Resize handle gold on hover. Dashed gold drop target.
- **Right rail:** AI reasoning cards (day strategy, task rationale, capacity notes). Guidelines progress pinned bottom.
- **Empty state:** Numbered setup steps with dismiss-all footer over faded grid. Non-mandatory.

### Next Steps (Phase 10)

- `/gsd:plan-phase 10` — create PLAN.md using these sketch findings as design contract
- `/gsd:ui-phase 10` — generate UI-SPEC.md (sketch-findings-jarvis skill auto-loads)

---

## Phase 11 Wrap-Up (appended 2026-05-26)

**Sketches processed:** 4 (007, 008, 009, 010)
**Design areas added:** AI Proposal Blocks · AI Generation Flow · AI Reasoning Display

### Included Sketches

| # | Name | Winner | Design Area |
|---|------|--------|-------------|
| 007 | proposal-overlay | B · Striped + Badge | AI Proposal Blocks |
| 008 | plan-my-day-flow | A · Rail CTA + Overlay Loading | AI Generation Flow |
| 009 | accept-reject-ui | B · Hover Icons (Compact) | AI Proposal Blocks |
| 010 | reasoning-rail-active | C · Timeline Dots | AI Reasoning Display |

### Key Decisions (Phase 11)

- **Overlay:** Diagonal stripes (45deg, 5% gold opacity) + floating "AI" gold pill badge positioned above block bounds. Strong "pending/draft" signal without diminishing content.
- **CTA:** Gold "✦ Plan my day" at top of reasoning rail (full width). Loading = overlay card with spinner + message. Post-gen: "↻ Replan" outline button.
- **Accept/Reject:** Hover-reveal circular 24px icons — autopilot assumes plan is good, controls on demand. Bulk bar with counter + Approve All/Reject All.
- **Reasoning:** Vertical timeline with gold dots connecting per-block reasoning. Strategy card overview at top. "Not scheduled" section explains skipped tasks. Guidelines projection pinned at bottom.
- **Animations:** Accept = green ring flash → solidify. Reject = fade-out + right-shift. Bulk approve = all solidify simultaneously + bar fades.
- **Feedback:** Optional "Why did you reject?" modal — non-blocking, skippable.

### Design Vibe
Smart autopilot. The AI is a confident executive assistant showing its work. It doesn't ask permission (hover-reveal > always-visible buttons). It labels itself clearly (floating badge). It explains its reasoning in a scannable timeline. You override only when you disagree.

### Next Steps (Phase 11)

- `/gsd:plan-phase 11` — create PLAN.md using these sketch findings + CONTEXT.md decisions
- `/gsd:ai-integration-phase 11` — generate AI-SPEC.md for the LLM prompt + validator design
