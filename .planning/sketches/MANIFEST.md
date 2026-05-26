# Sketch Manifest

## Design Direction

Phase 7 (Guidelines Domain) — `/guidelines` management page. Anchored in Jarvis's
existing visual system: warm cream `#faf7f2` page, white cards with `#e4ddd1` borders,
gold accents `#c89b63`, Fraunces serif page titles at 22px, single 640px-wide column,
text-only "+ New" CTA. The page must hold two object kinds (time-budget + rule)
with a soft/hard flag and a day-of-week mask, while feeling like a natural sibling
of `/goals`.

Sketches re-use the **real** Jarvis Tailwind tokens (mirrored in `themes/default.css`)
so any visual decision validated here ports straight into the actual page without
translation.

## Reference Points

- `frontend/src/pages/Goals.tsx` — closest structural analog (page header, "+ New", card list, hover-reveal secondary action, "Inactive" pill row at the bottom)
- `frontend/src/components/QuickAddModal.tsx` — `CyclePill` and `SelectPill` patterns for the rule-type and period choosers
- `frontend/src/components/InlineEdit.tsx` — click-to-edit primitive
- `.planning/phases/07-guidelines-domain/07-CONTEXT.md` — locked decisions D-01…D-18 for data shape, page structure, modal pattern, dow_mask format, soft/hard pill

## Sketches

| #   | Name | Design Question | Winner | Target | Tags |
|-----|------|----------------|--------|--------|------|
| 001 | guidelines-page-layout | How do Time Budgets and Rules sections coexist on one page; what does empty state read like? | **C · Single list + filter** (Phase 7) | D · C + AI prompt (backlog) | layout, page |
| 002 | guideline-card | How do dow chips, soft/hard pill, kind summary, and overflow menu fit on one card? | **A · Chips on side** | — | card, component |
| 003 | guideline-modal | How does one modal serve both `time_budget` and `rule` kinds without feeling glued together? | **C · Split grid** (Phase 7) | D · AI primary + C fallback (backlog) | form, modal |

## Winners — summary

- **Page layout (C):** Single combined list with a `All · Budgets · Rules` filter pill row and `kind-tag` chip on each card. Single `+ New guideline` CTA in the page header. Manual entry only.
- **Card (A):** Two-line card. Title + summary on the left; dow-chips + soft/hard pill clustered on the right; overflow `⋯` on the far right. Hard guidelines get a 3px `accent-red` left border.
- **Modal (C):** Single-screen split-grid. Field-list ("⏱ What / 📅 When / ⚖ Strictness") on the left, fields on the right. 640px wide. Opens kind-locked per CONTEXT.md D-11.

---

## Phase 10: Planner Page UI (Manual Mode)

### Design Direction

Focused workbench — dense with useful info, ready for action. GCal's clean time grid familiarity meets Sunsama's warm day-planner approach. Scan and schedule as equal citizens; the page must read well AND invite drag interaction without mode-switching.

### Reference Points

- Google Calendar — time grid, event blocks, drag-to-create/resize
- Sunsama / Akiflow — day-planner sidebar, warm/minimal, task scheduling workflow
- `frontend/src/components/DraggableTaskChip.tsx` — existing task chip with `@dnd-kit/core`
- `frontend/src/components/AppShell.tsx` — DndContext wrapper, CompanionRail layout
- `.planning/phases/10-planner-page-ui-manual-mode/10-CONTEXT.md` — locked decisions

### Sketches

| #   | Name | Design Question | Winner | Tags |
|-----|------|----------------|--------|------|
| 004 | planner-grid-layout | How does the time grid + rail layout feel at full width? Row density for focused workbench. | **v3: 3-column + urgency tiers + time budget** | layout, planner, page-structure |
| 005 | block-styles | What do task blocks and GCal events look like? How do they differentiate? | **A · Card Style** | blocks, components, interaction |
| 006 | empty-state | What does the planner look like for a new user? 3-item setup flow. | **B (v2) · Setup Steps + dismiss-all** | empty-state, onboarding, planner |

### Winners — summary

- **Layout (v3):** Three-column: left task rail (240px) + center time grid (48px rows, flex) + right reasoning rail (260px). Breaks existing single-rail AppShell pattern — planner gets a custom layout variant.
- **Left rail:** Time budget bar at top ("Xh Ym / 6h"), then urgency-tiered collapsible sections: Overdue (red) → Due Today (gold) → Upcoming (neutral). Task chips show priority dot, title, time estimate pill, effort category, due badge. Drag-handle dots on hover.
- **Blocks (A):** White cards with gold left-border for task blocks, gray left-border for GCal. Shadow + lift on hover. Resize handle bar at bottom. Drop target = dashed gold outline.
- **Right rail:** AI reasoning cards (day strategy, per-task rationale, capacity notes). Guidelines progress at bottom.
- **Empty state (B v2):** Numbered setup steps (GCal / Schedule task / Guidelines) with single footer "I'll set this up later — show me the planner" dismiss. Not all steps mandatory.

---

## Phase 11: AI Day Planner + Validator + Proposal UI

### Design Direction

Smart autopilot — decisive, clean, efficient. The AI proposes a complete day plan with confidence; you approve or tweak. The interaction assumes the plan is good until you object. Grid blocks show the plan, reasoning rail explains it, controls appear on demand.

### Reference Points

- Linear's opinionated project boards — confident AI-authored suggestions
- Superhuman's AI triage — pre-fills intelligently, easy override
- Existing Planner page (Phase 10) — three-column layout, gold task blocks, gray GCal blocks
- `.planning/phases/11-ai-day-planner-validator-proposal-ui/11-CONTEXT.md` — locked decisions D-01…D-16

### Sketches

| #   | Name | Design Question | Winner | Tags |
|-----|------|----------------|--------|------|
| 007 | proposal-overlay | How do AI-proposed blocks visually distinguish from committed blocks on the grid? | **B · Striped + Badge** | overlay, blocks, phase-11 |
| 008 | plan-my-day-flow | What does the Plan my day trigger-to-result flow feel like? | **A · Rail CTA + Overlay Loading** | cta, loading, flow, phase-11 |
| 009 | accept-reject-ui | How do per-block accept/reject and bulk approval interact? | **B · Hover Icons (Compact)** | interaction, accept-reject, phase-11 |
| 010 | reasoning-rail-active | How does the reasoning rail look when a proposal is active? | **C · Timeline Dots** | reasoning, rail, phase-11 |

### Winners — summary

- **Overlay (B):** Diagonal stripe pattern + floating "AI" gold pill badge above proposed blocks. Stripe = "not committed yet" signal. Same gold left-border as committed blocks.
- **CTA + Loading (A):** Gold "Plan my day" button at top of reasoning rail (most prominent). Loading = centered overlay card with spinner + message. Button becomes "Replan" outline after first generation.
- **Accept/Reject (B):** Compact circular ✓/✕ icons appear on hover (right side of block). Clean idle state — controls appear on demand. Bulk "Approve All" bar with counter at top of grid. Optional "why?" feedback modal on reject.
- **Reasoning Rail (C):** Strategy card at top + vertical timeline with gold dots connecting time-ordered reasoning entries. "Not scheduled" section explains skipped tasks. "Guidelines (if accepted)" pinned at bottom shows projected progress.

---

## Future target — backlogged

001-D (page-level AI prompt with extracted-preview flow) and 003-D (AI as primary modal entry, C split-grid as manual fallback) capture a future capability: free-text guideline entry like "4h deep work weekdays, no meetings before 10am" → Jarvis extracts N `pending_review` guidelines → user confirms each.

This work is **deferred to a backlog item** (see `.planning/BACKLOG.md`). It does not change Phase 7 scope; CONTEXT.md D-17 ("No AI in Phase 7") stays accurate. When the backlog item is promoted, the D variants here are the canonical design — implementer reads sketches 001-D and 003-D directly. No re-sketch required.
