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

## Future target — backlogged

001-D (page-level AI prompt with extracted-preview flow) and 003-D (AI as primary modal entry, C split-grid as manual fallback) capture a future capability: free-text guideline entry like "4h deep work weekdays, no meetings before 10am" → Jarvis extracts N `pending_review` guidelines → user confirms each.

This work is **deferred to a backlog item** (see `.planning/BACKLOG.md`). It does not change Phase 7 scope; CONTEXT.md D-17 ("No AI in Phase 7") stays accurate. When the backlog item is promoted, the D variants here are the canonical design — implementer reads sketches 001-D and 003-D directly. No re-sketch required.
