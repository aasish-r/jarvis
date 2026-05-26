---
name: sketch-findings-jarvis
description: Validated design decisions, CSS patterns, and visual direction from sketch experiments for Jarvis. Auto-loaded during UI implementation and ui-phase generation for the /guidelines page (Phase 7), the Planner page (Phase 10), the AI day planner proposal UI (Phase 11), and the backlogged AI prompt entry follow-up.
---

<context>
## Project: jarvis

### Phase 7 (Guidelines Domain)
`/guidelines` management page. Anchored in Jarvis's existing visual system: warm cream
`#faf7f2` page, white cards with `#e4ddd1` borders, gold accents `#c89b63`, Fraunces
serif page titles at 22px, single 640px-wide column. The sketches mirror the real
Tailwind tokens from `frontend/src/index.css`, so validated decisions port straight into
the implementation without translation.

### Phase 10 (Planner Page UI — Manual Mode)
`/planner` day-view page. Focused workbench feel — dense, ready for action. Three-column
layout breaking the standard single-rail AppShell pattern. Inspired by Google Calendar's
time grid + Sunsama/Akiflow's warm day-planner sidebar approach. Scan and schedule as
equal citizens.

Reference points used during intake:
- Google Calendar — time grid, drag-to-create/resize
- Sunsama / Akiflow — day-planner sidebar, warm/minimal, task scheduling
- `frontend/src/components/DraggableTaskChip.tsx` — existing @dnd-kit drag chip
- `frontend/src/components/AppShell.tsx` — DndContext wrapper, current single-rail layout

### Phase 11 (AI Day Planner + Validator + Proposal UI)
`/planner` AI proposal overlay. Smart autopilot vibe — decisive, clean, efficient.
The AI proposes a complete day plan with confidence; you approve or tweak. Controls
appear on demand (hover-reveal), reasoning explained via a timeline connector in the
right rail.

Reference points used during intake:
- Linear's opinionated project boards — confident AI-authored suggestions
- Superhuman's AI triage — pre-fills intelligently, easy override
- Existing Phase 10 planner — three-column layout, gold task blocks, gray GCal

Sketch sessions wrapped: 2026-05-22 (Phase 7), 2026-05-26 (Phase 10), 2026-05-26 (Phase 11)
</context>

<design_direction>
## Overall Direction

### Phase 7: Guidelines page
- **Single-column 640px page** matching `Goals.tsx`. No sidebars, no split columns.
- **Single combined list** with a top filter row (`All · Budgets · Rules`) plus a `kind-tag` chip on each card. No separate kind-grouped sections.
- **Two-line cards** with title + summary on the left and a right cluster of dow-chips + soft/hard pill, then an overflow `⋯` menu. Hard guidelines get a 3px `accent-red` left border.
- **640px split-grid modal** with a left field-list (`What / When / Strictness`) for orientation and stacked fields on the right. Modal opens kind-locked per CONTEXT.md D-11.

### Phase 10: Planner page
- **Three-column full-width layout:** Left task rail (240px) + Center time grid (flex, 48px rows) + Right reasoning rail (260px). Custom AppShell variant for `/planner` only.
- **Left rail — Task source:** Time budget bar at top, then urgency-tiered collapsible sections (Overdue → Due Today → Upcoming). Enriched task chips with priority, time estimate, effort, due badge.
- **Center — Time grid:** Compact 48px rows, card-style blocks (gold = task, gray = GCal), red now-line, 30-min snap. Block hover lifts with shadow; resize handle appears on hover.
- **Right rail — Reasoning:** AI reasoning cards (day strategy, per-task rationale, capacity). Guidelines progress pinned at bottom.
- **Empty state:** Setup steps card (numbered, dismissible) over faded grid backdrop. "I'll set this up later" footer dismisses entirely.

### Phase 11: AI Day Planner Proposal UI
- **Proposed block overlay:** Diagonal stripe pattern + floating "AI" gold badge. Stripe = "not committed" signal. Hover darkens stripes + adds shadow.
- **CTA:** Gold "✦ Plan my day" button at top of reasoning rail (full width, primary weight). Loading = centered overlay with spinner card. Post-generation: "↻ Replan" outline button.
- **Accept/Reject:** Hover-reveal compact circular 24px icons (✓/✕) on right side of block. Bulk "Approve All" bar sticky at top of grid with counter pill.
- **Reasoning rail:** Strategy card (gold-tinted, "✦ Day Strategy") + vertical timeline with gold dots connecting per-block reasoning. "Not scheduled" section for skipped tasks. "Guidelines (if accepted)" pinned at bottom.
- **Animations:** Accept = green ring flash → solidify to committed style. Reject = fade-out + right-shift + scale-down.
- **Feedback:** Optional "Why did you reject this?" modal — non-blocking, skippable.

## Backlog target — AI prompt entry

The sketches preserve a future direction (variants 001-D and 003-D) where AI prompt
becomes the primary entry surface on both the guidelines page and the modal. This is
**not** part of Phase 7 (CONTEXT.md D-17 forbids it) and is captured in
`.planning/BACKLOG.md`. When that backlog item is promoted, sketches 001-D and 003-D
are the canonical design — no re-sketch.
</design_direction>

<findings_index>
## Design Areas

| Area | Reference | Key Decision |
|------|-----------|--------------|
| Page layout (Ph7) | `references/page-layout.md` | Single combined list + filter pill row + kind tags on cards. AI prompt deferred to backlog. |
| Cards (Ph7) | `references/cards.md` | Two-line card; right-cluster (dow chips + soft/hard pill); 3px red left border for `is_hard`. |
| Forms (Ph7) | `references/forms.md` | 640px split-grid modal; kind-locked at open time. AI prompt as default deferred to backlog. |
| Planner layout (Ph10) | `references/planner-layout.md` | Three-column: left task rail + center grid + right reasoning. Breaks single-rail pattern. |
| Planner blocks (Ph10) | `references/planner-blocks.md` | Card-style blocks: gold left-border tasks, gray GCal. Hover lift, resize handle, dashed drop target. |
| Planner onboarding (Ph10) | `references/planner-onboarding.md` | Setup steps card with dismiss-all footer over faded grid backdrop. |
| AI Proposal Blocks (Ph11) | `references/ai-proposal-blocks.md` | Striped overlay + AI badge, hover-reveal accept/reject, bulk bar, animations. |
| AI Generation Flow (Ph11) | `references/ai-generation-flow.md` | Gold CTA at rail top, overlay loading card, Replan downgrade. |
| AI Reasoning Display (Ph11) | `references/ai-reasoning-display.md` | Timeline dots, strategy card, skipped tasks, guidelines projection. |

## Theme

The winning theme file is at `sources/themes/default.css`. It mirrors the Jarvis
Tailwind `@theme` block from `frontend/src/index.css` — same token names, same values.
Implementations should use the actual `var(--color-*)` Tailwind tokens, not duplicate
this file in the React bundle.

## Source Files

Each sketch's full HTML + README is preserved in `sources/` for complete reference:

- `sources/001-guidelines-page-layout/` — winner C, target D
- `sources/002-guideline-card/` — winner A
- `sources/003-guideline-modal/` — winner C, target D
- `sources/004-planner-grid-layout/` — winner v3 synthesis (3-column + urgency tiers)
- `sources/005-block-styles/` — winner A (card style)
- `sources/006-empty-state/` — winner B v2 (setup steps + dismiss)
- `sources/007-proposal-overlay/` — winner B (striped + badge)
- `sources/008-plan-my-day-flow/` — winner A (rail CTA + overlay loading)
- `sources/009-accept-reject-ui/` — winner B (hover icons)
- `sources/010-reasoning-rail-active/` — winner C (timeline dots)

Open them with: `open .planning/sketches/<sketch-dir>/index.html`
</findings_index>

<metadata>
## Processed Sketches

- 001-guidelines-page-layout (winner: C, target: D)
- 002-guideline-card (winner: A)
- 003-guideline-modal (winner: C, target: D)
- 004-planner-grid-layout (winner: v3 synthesis)
- 005-block-styles (winner: A — Card Style)
- 006-empty-state (winner: B v2 — Setup Steps + dismiss-all)
- 007-proposal-overlay (winner: B — Striped + Badge)
- 008-plan-my-day-flow (winner: A — Rail CTA + Overlay Loading)
- 009-accept-reject-ui (winner: B — Hover Icons Compact)
- 010-reasoning-rail-active (winner: C — Timeline Dots)

## Backlog Pointer

`.planning/BACKLOG.md` → "Guidelines AI prompt entry" — depends on Phase 7. Variants
001-D and 003-D are the canonical design.
</metadata>
