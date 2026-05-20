---
title: Wire JetBrains Mono to font-mono utility
created: 2026-05-20
source: 04-HUMAN-UAT.md Gap 2
severity: cosmetic
---

## Problem

`font-mono` Tailwind utility renders the default monospace stack (`ui-monospace, SFMono-Regular, ...`) instead of JetBrains Mono. Two coupled root causes:

1. `frontend/src/index.css:49` defines `--font-family-mono: "JetBrains Mono", ui-monospace, monospace;` inside the Tailwind 4 `@theme` block, but the `font-mono` utility in Tailwind 4 binds to `--font-mono` (without `-family-`). The token name doesn't match what the utility looks up.
2. JetBrains Mono is never loaded as a webfont — only Inter and Fraunces appear in `document.fonts`.

## Surface

- Numeric inputs in `frontend/src/components/DayMealsList.tsx` (Prepared (g), You ate (g), kcal) — all use `font-mono`.
- Any other `font-mono` site across the app inherits the same fallback.

## Suggested fix

1. Add a `<link>` to JetBrains Mono via Google Fonts in `frontend/index.html` (or self-host).
2. Rename the token in `index.css:49` from `--font-family-mono` to `--font-mono` (or add an alias).
3. Verify in DevTools: `font-mono` inputs now render JetBrains Mono.

## Why deferred

Pre-existing typography token gap, not caused by Plan 04-05. Surfaced during the dev-browser UAT for Phase 4 (UAT 6). All ROADMAP success criteria for Phase 4 still pass; only the editor's monospace numeric appearance is affected.
