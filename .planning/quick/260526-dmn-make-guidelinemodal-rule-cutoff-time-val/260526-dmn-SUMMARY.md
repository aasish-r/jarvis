---
quick_id: 260526-dmn
slug: make-guidelinemodal-rule-cutoff-time-val
date: 2026-05-26
status: complete
description: Make GuidelineModal Rule cutoff-time validation visible + fix save-button token regression surfaced during verification
---

# Quick Task 260526-dmn — Summary

## Goal

Make the GuidelineModal's validation feedback **loud** so users don't perceive the "Add guideline" / "Save changes" button as dead. Triggered by a live browser repro where the user clicked "+ New guideline" → "Rule" → "Add guideline" with no cutoff time, and the form silently rejected the save.

## What changed

### 1. Louder validation (planned)

`frontend/src/components/GuidelineModal.tsx` — three additions, presentation only:

- A `hasErrors` derivation from the `errors` state.
- Two small `inputClass()` helpers that swap `border-border-default` / `focus:border-border-focus` for `border-accent-red` / `focus:border-accent-red` when the relevant error is set.
- A red-tinted error banner (`bg-accent-red/10 text-accent-red border border-accent-red/30`) rendered above the footer when any error exists. The per-field error text is preserved.

Validation logic in `validate()`, `defaultsForKind`, `buildPayload`, and `handleSave` was **not** changed. No defaults were added to rules — the user explicitly chose "louder validation" over "sensible defaults" upstream.

`frontend/src/__tests__/Guidelines.test.tsx` — three appended tests:

- Empty cutoff time on Rule → click save → banner visible, input has `border-accent-red`, modal stays open, no API call.
- Fill the time → click save → banner gone, red border gone, `create` called with the right payload, modal closes.
- Same red-border assertion for the time_budget kind when target is 0.

### 2. Save-button token regression (unplanned, surfaced during verification)

While the user was verifying the louder-validation fix on the deployed page, they reported "the Save changes button is greyed out always." Investigation found the button's class was `bg-button-primary` / `hover:bg-button-primary-hover`, but the project's CSS var is `--color-bg-button-primary`, which Tailwind v4 exposes as `bg-bg-button-primary`. The wrong class resolved to no background → transparent fill → button looked dead.

This was a **pre-existing bug** — `git blame` shows it was introduced in `015dacb` (Phase 07-02, May 22, 2026) and has been wrong since the original modal landed. It surfaced now because the louder-validation work made the rest of the form work end-to-end, so the user actually got far enough to look at the footer button. Every other primary button in the codebase uses `bg-bg-button-primary`; this aligns the modal with the rest.

One-line change in the same file.

## Commits

| # | Commit | Title |
|---|--------|-------|
| 1 | `eae0e56` | `feat(260526-dmn): louder validation in GuidelineModal` |
| 2 | `36a460e` | `test(260526-dmn): assert louder validation in GuidelineModal` |
| 3 | `c58bc93` | `fix(260526-dmn): use bg-bg-button-primary token in GuidelineModal save button` |

## Verification

- `npx vitest run src/__tests__/Guidelines.test.tsx` → 16/16 pass (executor verified pre-merge).
- `npx eslint src/components/GuidelineModal.tsx` → clean (re-verified after the token fix).
- Browser verification (chrome-devtools MCP): on `/guidelines`, opened the edit modal for an existing budget; checked computed style of "Save changes" button → background is now `rgb(45, 42, 38)` = `#2d2a26` = `--color-bg-button-primary`. Pre-fix it was `rgba(0, 0, 0, 0)` (transparent).

## Deviations

1. **Out-of-scope fix included.** The save-button token bug was not in the original plan — the plan covered only the louder-validation diff. The fix was made and committed because the user surfaced it mid-verification of the same modal, the diff is one character per occurrence (two occurrences), and shipping the louder-validation work without it would leave the modal still looking broken. Atomic commits keep the two changes separable.
2. **Worktree manifest not used.** The orchestrator didn't write a `QUICK_WORKTREE_MANIFEST` JSON file before dispatch (the workflow's helper-script path), but the executor ran with `isolation="worktree"` and reported its branch back; cleanup proceeded by direct `git merge` + `git worktree remove --force` + `git branch -D`. No state was lost.
