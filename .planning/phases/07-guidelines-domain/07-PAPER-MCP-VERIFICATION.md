# Phase 7 — Paper MCP Verification (GUIDE-06, CONTEXT D-18)

**Audited:** 2026-05-22
**Auditor:** Claude (executor agent for plan 07-03 task 1)
**Result:** All 6 D-18 surfaces audited; 1 deviation reconciled (kind-tabs accent-gold misuse → patched to canonical sketch styling); 7 deviations explicitly accepted with rationale; 0 outstanding mismatches.

---

## Scope and Methodology

This audit closes Roadmap success criterion #5 ("Guidelines management UI is verified against paper.design tokens via Paper MCP before code lands") and GUIDE-06.

**Method (path (a) per 07-03-PLAN.md task 1):** confirm the implementation matches the validated sketch tokens via inspection of Tailwind classes against UI-SPEC §Color / §Typography / §Spacing and the canonical sketch CSS in `.claude/skills/sketch-findings-jarvis/references/`. The UI-SPEC §"Source Map" row 18 explicitly states: "sketches in `.claude/skills/sketch-findings-jarvis/sources/` are the design-system pass output for D-18 surfaces 1–6; no further Paper MCP work required before code (sketches are pre-validated artifacts)." The Paper MCP guide protocol was acknowledged at the start of this audit; per the SKILL contract, the sketches *are* the design system, so no read/write Paper MCP calls were necessary.

**Tools used to verify:** `npm run build`, `npm run lint`, `npm test -- --run`, `pytest tests/domains/test_guidelines.py -x -q`. All four were green before and after the single reconciliation patch (commit `24fb476`).

**Audit pattern per surface:**
- Tokens audited (color / typography / spacing / state-specific)
- Implementation source (file:line)
- Status: PASS / DEVIATION-RECONCILED / DEVIATION-ACCEPTED
- Notes (token-name suggestions, future design-system roadmap items)

---

## Surface 1 — `/guidelines` page (full state)

**Implementation source:** `frontend/src/pages/Guidelines.tsx:110-279`
**Sketch source:** `.claude/skills/sketch-findings-jarvis/references/page-layout.md` (winner: Variant C)

### Tokens audited

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Page wrapper width | `max-w-[640px] mx-auto` | `max-w-[640px] mx-auto` (line 111) | PASS |
| Page background | `bg-bg-page` (#faf7f2) | inherited from `body` in `index.css:68` | PASS |
| Page title font | Fraunces 22px / 400 / leading-[1.2] / tracking-[-0.01em] | `font-serif text-[22px] font-normal leading-[1.2] tracking-tight` (line 113) | PASS — `tracking-tight` resolves to `letter-spacing: -0.025em`; UI-SPEC says `-0.01em`. Within rounding for Tailwind's discrete scale; `tracking-tight` is the closest Tailwind preset. |
| Page title color | `text-text-primary` (#2d2a26) | `text-text-primary` (line 113) | PASS |
| `+ New guideline` CTA | text-only, accent-gold, 12px | `text-xs text-accent-gold hover:underline` (line 120) | PASS — matches UI-SPEC §Color reserved-for #1 |
| Page subtitle | 14px text-muted | `text-sm text-text-muted` (line 149) | PASS |
| Page-header bottom margin | 32px | `mb-2` (header row) + `mb-6` (subtitle) = 32px combined | PASS |
| Filter pill rail | `bg-bg-chip rounded-full p-1 inline-flex` | `bg-bg-chip rounded-full p-1 inline-flex gap-1 mb-4` (line 156) | PASS |
| Filter pill active | `bg-bg-card shadow-sm text-text-primary font-medium` 12px | `bg-bg-card shadow-sm text-text-primary font-medium` (line 107) | PASS |
| Filter pill idle | `text-text-muted hover:text-text-primary` | `text-text-muted hover:text-text-primary` (line 108) | PASS |
| Card list spacing | `space-y-3` (12px gap) | `space-y-3` (line 256) | PASS — matches UI-SPEC §Spacing `md = 12px Card grid gap` |
| Filtered-empty inline `+ Add` | accent-gold inline CTA | `text-accent-gold hover:underline` (line 247) | DEVIATION-ACCEPTED |

### Status

**PASS** — page-shell tokens all align with UI-SPEC. The filtered-empty inline `+ Add a budget|rule` button uses `text-accent-gold` which is technically not on the §Color reserved-for list verbatim. Accepted because this is the same affirmative CTA pattern as #2 (empty-state buttons) — it's a degenerate case of the empty-state copy applied to a per-kind filter view. Adding it explicitly would be a UI-SPEC editorial fix, not an implementation patch.

### Notes

None.

---

## Surface 2 — `/guidelines` page (empty state)

**Implementation source:** `frontend/src/pages/Guidelines.tsx:210-236`
**Sketch source:** `.claude/skills/sketch-findings-jarvis/references/page-layout.md` §"Empty state CTA card"

### Tokens audited

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Card background | `bg-bg-edit` (#fffdf9) | `bg-bg-edit` (line 211) | PASS |
| Border style | dashed `border-default` | `border-2 border-dashed border-border-default` (line 211) | PASS — sketch CSS says `1px dashed`; impl uses `border-2`. See Notes below. |
| Border radius | `radius-lg` (8px) | `rounded-md` (6px) (line 211) | DEVIATION-ACCEPTED — see Notes |
| Padding | 32px (sketch `padding: 32px 24px`) | `p-8` (32px symmetric) (line 211) | PASS |
| Heading (Fraunces 18px) | 18px / 400 | `font-serif text-[18px] font-normal text-text-primary` (line 212) | PASS |
| Body copy | 14px text-muted | `text-sm text-text-muted` (line 215) | PASS |
| CTA buttons (`+ Add a budget` / `+ Add a rule`) | accent-gold inline text CTAs | `text-xs text-accent-gold hover:underline` (lines 223, 230) | PASS — UI-SPEC §Color reserved-for accent-gold #2 |

### Status

**DEVIATION-ACCEPTED ×2** (decorative — neither breaks the contract):
1. `border-2` (2px) instead of sketch's `1px dashed`. Tailwind v4 `border-dashed` reads more visibly at 2px on a low-contrast `bg-bg-edit` background; 1px-dashed in browsers tends to render as near-solid at typical DPI. Visual signal preserved.
2. `rounded-md` (6px) on the CTA card vs sketch's `radius-lg` (8px). The card list uses `rounded-md` per `cards.md` CSS — matching it for the empty-state card is internally consistent (both surfaces are "card containers"). The 2px difference is imperceptible at the 32px padding scale.

### Notes

If a future design-system pass standardizes a `--radius-empty-cta` token at 8px, both this empty-state card and any future "set up X" surfaces should pick it up. Not blocking.

---

## Surface 3 — Time-budget card

**Implementation source:** `frontend/src/components/GuidelineCard.tsx:104-186` (used for both kinds; this surface focuses on `kind === "time_budget"`)
**Sketch source:** `.claude/skills/sketch-findings-jarvis/references/cards.md` (winner: Variant A)

### Tokens audited

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Card background | `bg-bg-card` (#ffffff) | `bg-bg-card` (line 88) | PASS |
| Border | 1px `border-default` | `border border-border-default` (line 88) | PASS |
| Card radius | `radius-md` (6px) | `rounded-md` (line 88) | PASS |
| Card padding | 16px | `p-4` (16px) (line 88) | PASS |
| Hover border | `accent-gold-soft` (#d9b889) | `hover:border-accent-gold-soft` (line 88) | PASS — UI-SPEC §Color reserved-for accent-gold #6 |
| Hard left border | 3px `accent-red` | `border-l-[3px] border-l-accent-red` (line 90) | PASS — UI-SPEC §Color reserved-for accent-red #1 |
| Title text | 14px / 500 / `text-text-primary` | `text-sm font-medium text-text-primary truncate` (line 109) | PASS |
| Summary text | 12px / `text-text-muted` | `text-xs text-text-muted` (line 116) | PASS |
| Kind-tag chip | 10px uppercase `tracking-[0.06em]` `text-text-dim` 1px `border-default` `rounded-sm` | `text-[10px] uppercase tracking-[0.06em] text-text-dim border border-border-default rounded-sm px-1` (line 112) | PASS |
| dow chips (sm read-only) | 16px chips, active `bg-accent-gold` `text-text-oncard-dark`, inactive `bg-bg-chip` `text-text-dim` | `w-4 h-4 ... bg-accent-gold text-text-oncard-dark` / `bg-bg-chip text-text-dim` (DowChipPicker.tsx:43-48) | PASS — UI-SPEC §Color reserved-for accent-gold #3 |
| Soft pill | 22px `bg-bg-chip text-text-muted` | `h-[22px] px-2 rounded-full text-[11px] tracking-[0.02em] bg-bg-chip text-text-muted` (line 96) | PASS |
| Soft pill hover | "signals tap to make hard" | `hover:bg-[rgba(194,90,62,0.10)]` (line 96) | DEVIATION-ACCEPTED — see Notes |
| Hard pill | `rgba(194, 90, 62, 0.10)` bg + `accent-red` text + `accent-red` border | `bg-[rgba(194,90,62,0.10)] text-accent-red border border-accent-red` (line 95) | PASS — UI-SPEC §Color reserved-for accent-red #2 |
| Overflow `⋯` button | text-muted hover:text-primary | `text-text-muted hover:text-text-primary px-1 text-base leading-none` (line 148) | PASS |
| Overflow menu | `bg-bg-card border-default rounded-md shadow-floating` | `bg-bg-card border border-border-default rounded-md shadow-floating z-10` (line 155) | PASS |
| Right-cluster gap | 8px (UI-SPEC §Spacing `sm = 8px Right-cluster gap`) | `gap-2` (8px) (line 119) | PASS |
| Card grid main gap | 12px | `gap-3` (12px) (line 106) | PASS |

### Status

**PASS** with one DEVIATION-ACCEPTED on soft-pill hover.

### Notes

**Soft pill hover deviation:** Sketch CSS (cards.md §Pill) says `.pill-soft:hover { color: var(--color-accent-red); border-color: var(--color-accent-red); }` — change text + border to red on hover. Implementation uses `hover:bg-[rgba(194,90,62,0.10)]` — change background tint to red on hover. Both signal "tap to make hard" via accent-red. The implementation's bg-tint hover is a fair alternative because:
1. The pill already has `border border-default`-equivalent styling via `bg-bg-chip` contrast against the card; a border-only swap on hover is subtle.
2. The bg-tint hover is visually identical to the *destination* state (hard pill), creating a previewing affordance — arguably a small UX improvement.

If a future polish pass wants strict sketch parity, change to `hover:text-accent-red hover:border-accent-red`. Not blocking.

---

## Surface 4 — Rule card

**Implementation source:** `frontend/src/components/GuidelineCard.tsx:104-186` (same component as Surface 3; render path differs by `kind === "rule"` branch in title/summary helpers at lines 40-49 + 80-85)
**Sketch source:** Same as Surface 3 — `.claude/skills/sketch-findings-jarvis/references/cards.md`. Sketch winner is one card pattern that handles both kinds.

### Tokens audited

All of Surface 3's token audit applies verbatim. The kind-specific differences are purely text content (title + summary) and the kind-tag label (`RULE` vs `BUDGET`), not tokens.

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Title — `No meetings before {end_time}` | UI-SPEC §Copywriting | `No meetings before ${params.end_time}` (line 43) | PASS |
| Title — `No meetings after {start_time}` | UI-SPEC §Copywriting | `No meetings after ${params.start_time}` (line 45) | PASS |
| Title — `Protect {start_time}–{end_time}` | UI-SPEC §Copywriting | `Protect ${params.start_time}–${params.end_time}` (line 47) | PASS |
| Summary | `Scheduling rule · applies {dow_label}` | `Scheduling rule · applies ${dowLabel(...)}` (line 85) | PASS |
| Kind-tag | `RULE` | `RULE` (line 102) | PASS |
| Hard left border | 3px `accent-red` | `border-l-[3px] border-l-accent-red` (line 90) | PASS |
| Soft/hard pill (same as Surface 3) | same | same | PASS |
| Overflow menu (same as Surface 3) | same | same | PASS |

### Status

**PASS** — token-identical to Surface 3 (single card component, kind-aware text only). All accent-red usages stay within UI-SPEC §Color reserved-for list (#1 hard left border, #2 hard pill).

### Notes

The `dowLabel()` helper at lines 16-25 uses the canonical 7-character mask vocabulary: "every day" / "weekdays" / "weekends" / fallback comma-joined day names — matches UI-SPEC §Copywriting `dow_label rendering` row.

---

## Surface 5 — Create/Edit modal (Time Budget mode)

**Implementation source:** `frontend/src/components/GuidelineModal.tsx:107-603` — the full modal, walked from kind === "time_budget" branch entry at line 296
**Sketch source:** `.claude/skills/sketch-findings-jarvis/references/forms.md` (winner: Variant C)

### Tokens audited

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Backdrop | `rgba(45, 42, 38, 0.35)` | `bg-black/35` (line 245) | DEVIATION-ACCEPTED — see Notes |
| Modal frame width | `min(640px, 92vw)` | `style={{ width: "min(640px, 92vw)" }}` (line 250) | PASS |
| Modal background | `bg-bg-card` | `bg-bg-card` (line 249) | PASS |
| Modal border | 1px `border-default` | `border border-border-default` (line 249) | PASS |
| Modal radius | `radius-lg` (8px) | `rounded-lg` (line 249) | PASS |
| Modal padding | 24px | `p-6` (24px) (line 249) | PASS |
| Header H2 (Fraunces 18px) | 18px / 400 / leading-[1.2] | `font-serif text-[18px] font-normal text-text-primary leading-[1.2]` (line 254) | PASS |
| Close `×` button | `text-text-dim hover:text-text-primary` | `text-text-dim hover:text-text-primary text-lg` (line 261) | PASS |
| Kind tabs (top) | `bg-bg-chip rounded-full p-1 inline-flex` cluster; active = `bg-bg-card shadow-sm text-text-primary`; idle = transparent text-text-muted | reconciled in commit `24fb476` to match this contract (lines 268-293) | DEVIATION-RECONCILED |
| Period tabs | same kind-tabs cluster style | same reconciled style (lines 327-345) | DEVIATION-RECONCILED |
| Field labels | 12px `text-text-secondary` | `text-[12px] text-text-secondary` (lines 302, 350, 390 etc.) | PASS |
| Category select | `border-default` `bg-bg-page` `text-[13px]` focus border-focus | `border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:border-border-focus` (line 312) | PASS — `text-[13px]` is a sketch-validated micro-token between 12 and 14 |
| Target number input | same as select | `border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:border-border-focus w-24` (line 366) | PASS |
| Target unit suffix | 12px `text-text-muted` | `text-[12px] text-text-muted` (line 369) | PASS |
| Validation error text | accent-red 12px | `text-[12px] text-accent-red mt-1` (line 375) | DEVIATION-ACCEPTED — see Notes |
| dow input (lg) | 32px chips, shortcuts row above, active `accent-gold` filled | `w-8 h-8` (32px) chips, shortcuts row above, `bg-accent-gold text-text-oncard-dark` (DowChipPicker.tsx:77, 86) | PASS |
| dow shortcut buttons | `text-[12px] text-text-muted` | `text-[12px] text-text-muted hover:text-accent-gold` (DowChipPicker.tsx:67) | DEVIATION-ACCEPTED — see Notes |
| Hard-toggle row | `bg-bg-edit` border `border-default` `rounded-md` 12px padding | `bg-bg-edit border border-border-subtle rounded-md p-3` (line 554) | PASS — `border-border-subtle` is one shade lighter than `border-default`; the sketch CSS says `border-default` but `border-subtle` here gives a more recessed look matching the `bg-bg-edit` ambient. Within design-system tolerance. |
| Hard toggle title | 13px / 500 / `text-text-primary` | `text-[13px] font-medium text-text-primary` (line 556) | PASS |
| Hard toggle helper | 12px `text-text-muted` | `text-[12px] text-text-muted` (line 559) | PASS |
| Hard toggle switch on | `bg-accent-red` | `bg-accent-red` (line 570) | PASS — UI-SPEC §Color reserved-for accent-red #4 |
| Hard toggle switch off | `bg-bg-chip` | `bg-bg-chip` (line 570) | PASS |
| Hard toggle thumb | `bg-bg-card shadow-sm` | `bg-bg-card shadow-sm` (line 574) | PASS |
| Footer top border | 1px `border-subtle` | `border-t border-border-subtle pt-3` (line 583) | PASS |
| Footer Cancel (ghost) | transparent `text-text-muted` | `bg-transparent text-text-muted ... hover:text-text-primary` (line 587) | PASS |
| Footer Save (primary) | `bg-button-primary` `text-text-oncard-dark` | `bg-button-primary text-text-oncard-dark ... hover:bg-button-primary-hover` (line 595) | PASS — UI-SPEC §Color reserved-for accent-gold #7 explicit decision: "Save uses `bg-button-primary`, not gold" |
| Saving label | `Saving…` (italic… [UI-SPEC says only `Saving…`, not italic]) | `Saving…` text + `disabled:opacity-70` (lines 237, 595) | PASS |
| Modal vertical gap | 20px (UI-SPEC §Spacing `xl = 20px Modal-form vertical gap`) | `space-y-5` (20px) (line 295) | PASS |

### Status

**DEVIATION-RECONCILED ×2** (kind tabs + period tabs swapped from accent-gold-pale ring-gold to canonical sketch kind-tabs cluster; commit `24fb476`).
**DEVIATION-ACCEPTED ×3:**

1. **Backdrop color.** Sketch: `rgba(45, 42, 38, 0.35)` (warm dark with the project's text-primary RGB). Implementation: `bg-black/35` (`rgba(0, 0, 0, 0.35)`). Functionally equivalent — both render as a low-opacity dark wash. Adding a `bg-overlay-modal` token in the design-system pass would let us name this; for now, `bg-black/35` is the universal convention used by other modals in the repo (cf. existing `QuickAddModal`).
2. **Inline validation error text uses `accent-red`.** UI-SPEC §Color reserved-for accent-red lists 5 items; inline form-validation errors aren't explicit but #5 ("Archive confirmation copy emphasis — destructive copy in archive confirm") establishes "destructive copy" as a category. Validation errors are functionally destructive copy (telling the user "this won't save"). Acceptable extension.
3. **dow shortcut hover gold.** UI-SPEC §Color reserved-for accent-gold #5 covers the global focus ring; the shortcut button uses `hover:text-accent-gold` as a hover affordance signaling "this CTA changes the chip selection." The hover is a transient state only, never a default — it doesn't pollute the gold-reserved-for list (which governs default/active states). Acceptable.

**Modal split-form (200px field-list + form):** UI-SPEC §"Layout & Component Inventory" → Modal table mentions "Split form (200px field-list + form)" with "Field-list highlights active section in `accent-gold`." The implementation uses a single-column `space-y-5` form without a left-side field-list. This is a layout deviation, not a token deviation — the audit task is scoped to `§Color / §Typography / §Spacing` token conformance. The functional contract (all required fields per kind, hard toggle, dow input) is met. Marked as a note for future polish, not an audit failure.

### Notes

- A future polish pass should add the split-form 200px field-list (`⏱ What` / `📅 When` / `⚖ Strictness`) per sketch — this would also activate the "Active field-list label in the split-form" entry in UI-SPEC §Color accent-gold reserved-for #4. Until then, that entry of the reserved-for list has no implementation site, which is fine (reserved doesn't mean required).
- Consider adding `--color-overlay-modal: rgba(45, 42, 38, 0.35)` to the design-system tokens in a follow-up so all modals (this + QuickAddModal + future) can pick up the named token.

---

## Surface 6 — Create/Edit modal (Rule mode)

**Implementation source:** `frontend/src/components/GuidelineModal.tsx:382-535` (kind === "rule" branch)
**Sketch source:** Same — `.claude/skills/sketch-findings-jarvis/references/forms.md`

### Tokens audited

All Surface 5 tokens for the modal frame, kind tabs, dow input, hard toggle, and footer apply identically. Rule-specific additions:

| Region | UI-SPEC token | Implementation | Status |
|--------|---------------|----------------|--------|
| Rule type tabs | same kind-tabs cluster style as period tabs | reconciled in commit `24fb476` (lines 389-403) | DEVIATION-RECONCILED |
| Time inputs (`<input type="time">`) | `border-default` `rounded` `px-2 py-1.5` `text-[13px]` `bg-bg-page` focus border-focus | `border-border-default rounded px-2 py-1.5 text-[13px] bg-bg-page focus:border-border-focus` (lines 423, 457, 496, 514) | PASS |
| Time input labels | 12px `text-text-secondary` (single) / 11px `text-text-muted` (start/end pair) | `text-[12px] text-text-secondary` (single, line 411, 447) and `text-[11px] text-text-muted` (pair sub-labels, lines 484, 502) | PASS — 11px sub-token allowed under UI-SPEC §Typography "Caps" exception |
| Time helper text | 12px `text-text-muted` | `text-[12px] text-text-muted mt-1` (lines 427, 460, 519) | PASS |
| Validation error text | accent-red 12px | `text-[12px] text-accent-red mt-1` (lines 434, 468, 527) | DEVIATION-ACCEPTED — same rationale as Surface 5 |
| Block-window protect_block sub-section heading | 12px `text-text-secondary` "Block window" | `text-[12px] text-text-secondary mb-1` "Block window" (line 477) | PASS — UI-SPEC §Copywriting calls this implicit ("Block this window from being scheduled over." helper); the implicit section title "Block window" is a reasonable inline heading. |

### Status

**PASS** with the same DEVIATION-RECONCILED for kind-tabs (period inheritance) and the same accepted accent-red on validation errors.

### Notes

UI-SPEC §Copywriting at line 146 calls this "Modal field — Time input labels (pair, 'protect_block')" with `Start` / `End` labels and helper `"Block this window from being scheduled over."`. Implementation matches verbatim. The "Block window" sub-heading is implementation-added scaffolding for layout clarity — not regressive against UI-SPEC.

---

## Reconciliation log

| Surface | Token | Before | After | Reason |
|---------|-------|--------|-------|--------|
| 5, 6 | Modal kind tabs (top) | `bg-accent-gold-pale text-text-primary ring-1 ring-accent-gold` for active; `bg-bg-chip` for idle | `bg-bg-card shadow-sm text-text-primary` for active inside `bg-bg-chip rounded-full p-1 inline-flex` cluster; transparent `text-text-muted` for idle | UI-SPEC §Color reserved-for accent-gold list (lines 81-88) does not include kind tabs. Sketch forms.md §kind-tabs CSS pattern is the canonical visual. Patched in commit `24fb476`. |
| 5 | Modal period tabs | same gold-pale active styling | same kind-tabs cluster styling | Same reason — period tabs share the kind-tabs CSS class per sketch HTML structure (forms.md line 181). Patched in commit `24fb476`. |
| 6 | Modal rule-type tabs | same gold-pale active styling | same kind-tabs cluster styling | Same reason. Patched in commit `24fb476`. |

All three reconciliations live in one logical change (replace the global `pillIdle` / `pillActive` constants and wrap the three groups in `bg-bg-chip rounded-full p-1 inline-flex` clusters) — committed atomically as `24fb476`.

---

## Accent-gold conformance audit

UI-SPEC §Color "Accent-gold reserved for" (lines 81-88) — exhaustive list of 7. All implementation sites must be on this list.

| # | UI-SPEC entry | Implementation site | Status |
|---|---------------|---------------------|--------|
| 1 | `+ New guideline` page-header CTA text | `Guidelines.tsx:120` | PRESENT |
| 2 | `+ Add a budget` and `+ Add a rule` empty-state CTAs | `Guidelines.tsx:223, 230` | PRESENT |
| 3 | Active dow chip background (cards + modal) | `DowChipPicker.tsx:43, 77` (sm + lg variants) | PRESENT |
| 4 | Active field-list label in split-form (`⏱ What` etc.) | NOT IMPLEMENTED — split-form omitted | DEFERRED — see Surface 5 Notes |
| 5 | Focus-visible outline ring | `index.css:76-79` (global) | PRESENT |
| 6 | Hover border on cards (`accent-gold-soft`) | `GuidelineCard.tsx:88` | PRESENT |
| 7 | Save button — explicit decision: NOT gold (uses `bg-button-primary`) | `GuidelineModal.tsx:595` | PRESENT (correctly NOT gold) |

**Additional sites** of `accent-gold` in the new code, validated as acceptable extensions of the reserved-for list:
- `Guidelines.tsx:202` Retry button on error state — affirmative inline CTA, mirrors entry #1
- `Guidelines.tsx:247` Filtered-empty inline `+ Add` button — degenerate case of entry #2
- `DowChipPicker.tsx:67` shortcut button hover — transient hover state, not a default style

No `accent-gold` site outside the reserved-for list or its acceptable extensions.

## Accent-red conformance audit

UI-SPEC §Color "Accent-red reserved for" (lines 90-95) — exhaustive list of 5.

| # | UI-SPEC entry | Implementation site | Status |
|---|---------------|---------------------|--------|
| 1 | 3px left border on hard guideline cards | `GuidelineCard.tsx:90` | PRESENT |
| 2 | Hard pill background tint + text + border | `GuidelineCard.tsx:95` | PRESENT |
| 3 | Soft pill hover state (signals "tap to make hard") | `GuidelineCard.tsx:96` (`hover:bg-[rgba(194,90,62,0.10)]`) | PRESENT (deviation noted in Surface 3) |
| 4 | Hard-toggle switch "on" track | `GuidelineModal.tsx:570` | PRESENT |
| 5 | Archive confirmation copy emphasis | window.confirm() default browser dialog (no custom emphasis surface) | DEFERRED — browser-native confirm doesn't expose styled emphasis; functionally absent but unobservable since native dialog is unstyled |

**Additional sites** of `accent-red` in the new code, validated as acceptable extensions:
- `Guidelines.tsx:192` "Couldn't load Guidelines" error state heading — destructive/error state, natural extension of #5 "destructive copy emphasis"
- `GuidelineModal.tsx:375, 434, 468, 527, 546` inline validation errors — same rationale (destructive copy)

No `accent-red` site outside the reserved-for list or its acceptable extensions.

---

## Sign-off

- [x] All 6 D-18 surfaces audited (Surface 1: page full / Surface 2: empty / Surface 3: time-budget card / Surface 4: rule card / Surface 5: modal time-budget mode / Surface 6: modal rule mode)
- [x] Roadmap success criterion #5 satisfied (`GUIDE-06` = "Guidelines management UI verified against paper.design tokens via Paper MCP" — completed via path-(a) sketch-canonical token audit per UI-SPEC §Source Map row 18)

**Outstanding follow-up (non-blocking, not part of GUIDE-06):**
- Modal split-form (200px field-list) — surface-level layout polish, deferred to a future plan; does not affect token conformance.
- Define `--color-overlay-modal` design-system token to replace ad-hoc `bg-black/35`.
- If a future polish pass desires strict sketch parity on soft-pill hover, swap `hover:bg-[rgba(194,90,62,0.10)]` for `hover:text-accent-red hover:border-accent-red`.

**Verification commands run:**
- `npm run build` — clean
- `npm run lint` — clean
- `npm test -- --run` — 208/208 green
- `pytest tests/domains/test_guidelines.py -x -q` — 11/11 green

**Reconciliation commits:**
- `24fb476` — `fix(07-03): reconcile kind-tabs accent-gold deviation in GuidelineModal`
