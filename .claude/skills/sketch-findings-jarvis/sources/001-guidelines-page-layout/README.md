---
sketch: 001
name: guidelines-page-layout
question: "How do Time Budgets and Rules sections coexist on one page; what does empty state read like?"
winner: "C"
target: "D"
tags: [layout, page]
---

# Sketch 001: Guidelines page layout

## Design Question

CONTEXT.md D-10 locks "two visually-grouped sections" but doesn't pin geometry.
This sketch asks: do the two kinds **stack** (Goals.tsx-style), **split** (two columns
side by side), or **merge** with a kind filter?

Empty state is also up for grabs (D-10): does the empty CTA card show two buttons,
or do per-section "+ Add your first…" lines do the work?

## How to View

    open .planning/sketches/001-guidelines-page-layout/index.html

Each variant has a state-cycler at the top to flip between **Populated / Only one
section / Empty** — feel each state, not just resting.

## Variants

- **A: Stacked sections** — Time Budgets on top, Rules below, each with its own header + "+ Add" link. Mirrors Goals.tsx exactly. Single 640px column. Empty state shows one centered CTA card with two buttons; per-section empty shows a faint inline "+ Add your first…".
- **B: Split columns** — Two side-by-side columns at 880px wide (only on desktop). Each column has its own header and "+ Add" link. Tighter signal-density; might feel busy on small data.
- **C: Single combined list + filter** — One unified list, with a pill-style filter row at the top (`All · Budgets · Rules`) and a `kind-tag` chip on each card. Single "+ New guideline" CTA in the page header that opens a kind-picker step.
- **D ★ WINNER: Synthesis — C + AI prompt as primary surface** — The C layout (single list + filter row + kind tags) plus a persistent AI prompt block at the top of the page. User types `"4h deep work weekdays, no meetings before 10am"` → Jarvis extracts multiple guidelines → user confirms / edits / discards each one in a `pending review` preview card. Manual entry is still available via `+ New manually` in the header. State cycler shows: **resting / thinking / extracted preview / empty**.

## What to Look For

- **Empty state legibility** — does the centered CTA card read as inviting and clear, or generic and bland?
- **Hierarchy between the two kinds** — does "stacked" make Rules feel secondary? Does "split" make them feel equal in a way that's confusing for a small data set?
- **Add affordance** — section-scoped "+ Add a budget" / "+ Add a rule" (A, B) vs unified "+ New guideline" (C). C requires a kind-picker step on click — does that feel worth the simpler page header?
- **Consistency with /goals** — A is a literal Goals.tsx clone. Picking B or C means accepting a one-off divergence from the established Jarvis pattern. Is the divergence earned?
- **Scaling to many guidelines** — what does each layout look like at 6 budgets + 6 rules?

## Winner — split: C ships in Phase 7, D is the backlog target

**Phase 7 implementation (`winner: C`):** Single combined list with `All · Budgets · Rules` filter row, `kind-tag` chip on each card, `+ New guideline` CTA in the page header. Honors CONTEXT.md D-17 ("No AI / LLM dependency in Phase 7").

**Future target (`target: D`):** AI prompt block at the top of the page is the foreground entry path. User types a free-text guideline → Jarvis extracts N pending guidelines → user confirms / edits / discards each in a `pending review` preview card. Manual entry remains via `+ New manually` in the header.

The D variant stays in this sketch as the canonical visual target. When the backlog item ships, the implementer reads this README and 001-D directly — no re-sketching needed.

**See:** `.planning/BACKLOG.md` → entry "Guidelines AI prompt entry" for the deferred work.
