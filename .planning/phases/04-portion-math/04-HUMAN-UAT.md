---
status: partial
phase: 04-portion-math
source: [04-VERIFICATION.md]
started: 2026-05-20T11:20:00Z
updated: 2026-05-20T11:20:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Capture portion meal via journal and verify editor shows portion row with parenthetical
expected: Editor displays `Total (250g of …g) NNN kcal` parenthetical and `Prepared (g)` / `You ate (g)` inputs with captured values; ingredient rows show recipe-view kcal (~530 for 200g paneer)
result: [pending]

### 2. Toggle You ate (g) to equal Prepared (g) and verify total roughly doubles
expected: Going from 250g consumed/506g prepared to 506g/506g doubles displayed total kcal
result: [pending]

### 3. Open a non-portion meal (e.g. 'had 200g paneer for lunch') and verify only the ✐ split portion affordance is shown
expected: Two numeric inputs are hidden; clicking the link reveals them with both pre-filled to ingredient grams sum
result: [pending]

### 4. Open a legacy meal (logged before phase shipped), edit only time, save, then inspect DB
expected: `prepared_total_g` and `consumed_g` remain NULL on the row — no silent backfill
result: [pending]

### 5. Round-trip identity: open a portioned meal at 250g/506g, save without changes, reopen — values unchanged
expected: Persisted kcal and ingredient rows match exactly after open→save→reopen with no edits
result: [pending]

### 6. Confirm typography matches design tokens (Inter labels, JetBrains Mono numerics, text-text-muted affordance)
expected: Labels render in Inter; numeric input values render in JetBrains Mono; ✐ split portion link uses muted text color
result: [pending]

## Summary

total: 6
passed: 0
issues: 0
pending: 6
skipped: 0
blocked: 0

## Gaps
