---
phase: 07
phase_name: "guidelines-domain"
project: "Jarvis — AI Life Coach"
generated: "2026-05-22"
counts:
  decisions: 10
  lessons: 5
  patterns: 8
  surprises: 4
missing_artifacts:
  - "07-UAT.md (Phase 7 UAT was inlined into 07-03-PLAN.md Task 2 + signed off in 07-03-SUMMARY.md; no standalone UAT file)"
---

# Phase 07 Learnings: guidelines-domain

## Decisions

### Single-table model with `kind` discriminator + JSON `params`
One `guidelines` table holds both `time_budget` and `rule` kinds; the `params` column is JSON; the column has NO `CHECK` constraint on `kind` so `frequency_budget` (Phase 11+) can be added without a migration.

**Rationale:** D-01/D-02 — keep schema flat for the locked Phase 9/10/11 consumer contract; defer multi-table normalization until cardinality justifies it.
**Source:** 07-01-PLAN.md, 07-01-SUMMARY.md

---

### Pydantic discriminated-union as the API-boundary validator
`GuidelineParams = Annotated[Union[TimeBudgetParams, RuleParams], Field(discriminator="kind")]`. Each kind defines its own `BaseModel` with `kind: Literal[...] = "..."`; per-type required-field rules live in a `model_validator(mode="after")`.

**Rationale:** Column stays JSON, but Pydantic enforces the structural contract before persistence — no garbage in the DB. Documented in `schemas.py` as a NEW repo convention.
**Source:** 07-01-PLAN.md, 07-01-SUMMARY.md

---

### DELETE-as-archive (soft delete via `status` column)
`DELETE /api/guidelines/{id}` calls `archive_guideline()` which sets `status="archived"`. No hard-delete service function is exposed. Reads filter via optional `?status=` query param.

**Rationale:** D-09 — preserves history and lets the UI restore archived guidelines later without resurrection logic; mirrors `goals.status` precedent.
**Source:** 07-01-PLAN.md, 07-01-SUMMARY.md

---

### Locked consumer-contract `list_guidelines(db, user_id, status='active')`
The Phase 9/10/11 hot read path is committed before the consumers exist. Service signature is treated as a stable interface.

**Rationale:** Avoids cascading rework when downstream phases land. A composite `(user_id, status)` index supports the call directly.
**Source:** 07-01-PLAN.md, 07-01-SUMMARY.md

---

### UI-SPEC overrides CONTEXT D-10 — single combined list + filter row
CONTEXT had stacked sections per kind; UI-SPEC replaced with a single list + `All / Budgets / Rules` filter pill row, sketch-validated.

**Rationale:** Fewer empty states to design; the filter row also yields counts at-a-glance. UI-SPEC documents the override explicitly so future readers know it's intentional.
**Source:** 07-02-PLAN.md, 07-02-SUMMARY.md

---

### Save button uses `bg-button-primary` (#2d2a26), not accent-gold
UI-SPEC §Color reserved-for list ends with this explicit decision; gold is reserved for nav, links, active chips.

**Rationale:** Token discipline — accent colors stay scarce so they retain meaning. Documented in UI-SPEC reserved-for list.
**Source:** 07-02-SUMMARY.md, 07-PAPER-MCP-VERIFICATION.md (referenced in 07-03-SUMMARY.md)

---

### `window.confirm` wired at the page, not the card
`GuidelineCard` is presentational; `Guidelines.tsx::handleArchive` owns the prompt copy and calls `archive()` only on confirm.

**Rationale:** Centralizes UI-SPEC §Copywriting prompt copy at one site; keeps the card a pure render component; tests for "cancel respects" target the parent flow.
**Source:** 07-02-SUMMARY.md

---

### Paper MCP audit path (a) — implementation-vs-sketch cross-check
Used the validated sketches under `.claude/skills/sketch-findings-jarvis/sources/` as the canonical contract; Paper MCP loaded `get_guide` + `get_basic_info` only, did not re-render against an external design system.

**Rationale:** SKILL explicitly designates sketches as pre-validated artifacts for D-18 surfaces 1–6 — no Paper MCP re-render adds value when the sketch baseline already exists.
**Source:** 07-03-PLAN.md, 07-03-SUMMARY.md

---

### Migration `down_revision` retargeted to `rcmp_rollups_2605`
Plan suggested `tz_users_2605`; actual `alembic heads` showed `rcmp_rollups_2605` (a data-migration that landed after the tz_users column add).

**Rationale:** Pointing at the wrong parent would have produced a "multiple heads" error on `alembic upgrade head`. The plan itself anticipated this drift and instructed `alembic heads` verification.
**Source:** 07-01-SUMMARY.md (Deviations §1)

---

### CR-01/CR-02/CR-03 critical fixes folded into the phase before close
Three code-review findings (archived guidelines refetched, `GuidelineUpdate` kind/params drift, `setattr` allowlist) were patched, with 3 net new tests, before VERIFICATION ran.

**Rationale:** Verification scoring required all critical findings closed; CR fixes raised backend tests from 11 → 14 and tightened the PATCH surface.
**Source:** 07-VERIFICATION.md, 07-REVIEW.md (referenced)

---

## Lessons

### ESLint `react-hooks/set-state-in-effect` blocks the "reset state when modal opens" effect pattern
The codebase enforces `--max-warnings 0`. A `useEffect` that calls 8 `setState`s when `open` flips will fail lint. Workaround is the outer-shell + inner-component split — `Outer` returns `null` when closed; `Inner` mounts fresh each open and uses `useState` initializers from props.

**Context:** Discovered during Plan 02 Task 2 when `GuidelineModal`'s reset-on-open effect tripped the rule. Pattern is now reusable for any future modal that needs prop-driven initial state.
**Source:** 07-02-SUMMARY.md (Deviations §1)

---

### `detect-secrets` pre-commit hook is fragile to `ruff format` reflowing inline pragma comments
Inline `# pragma: allowlist secret` placed at the end of a `json={...}` block was reflowed by `ruff format` onto the closing brace line, separating the pragma from the actual literal — `detect-secrets` then flagged the password line.

**Context:** Hit on Plan 01 Task 3 commit. Fix: hoist the literal into a module-level constant with both pragmas (`# noqa: S105  # pragma: allowlist secret`) on the same line that contains the literal — invariant under format passes.
**Source:** 07-01-SUMMARY.md (Deviations §2)

---

### `conftest.py` must explicitly import every domain's models module
The in-memory test DB is built via `Base.metadata.create_all`, which only sees models that have been imported. New domains must add `import app.domains.<name>.models  # noqa: F401` to `backend/tests/conftest.py` or every test fails with `no such table`.

**Context:** Plan 01 Task 1. Plan didn't call this out; it was a Rule 2 (Missing Critical) deviation auto-fixed during execution.
**Source:** 07-01-SUMMARY.md (Deviations §3)

---

### `await db.refresh()` is required after `flush()` to get `server_default` values into the response
The Plan said to mirror `goals/service.py` which only flushes; but `GuidelineResponse` needs `created_at`/`updated_at` (server_default) and `params` (default=dict at the ORM level) populated for the just-created row. Without refresh, response shape breaks.

**Context:** Plan 01 Task 2; caught when `test_create_time_budget` failed asserting `dow_mask == "MTWTF--"` (which depends on the DB-side default writeback).
**Source:** 07-01-SUMMARY.md (Deviations §4)

---

### Worktree initialization needs `npm install` before any tsc/lint/test runs
`git worktree add` doesn't carry `frontend/node_modules` from the main repo, so `npx tsc` and `npm run lint` both fail with `command not found` until `npm install` is run once in the worktree's `frontend/`.

**Context:** Plan 02 Task 1 — first verification command failed. Trivial to fix but worth knowing for future worktree-based execution.
**Source:** 07-02-SUMMARY.md (Deviations §2)

---

## Patterns

### Discriminated-union Pydantic schema for kind-driven JSON params columns
Each kind has its own BaseModel with `kind: Literal["..."] = "..."`. Aggregate via `Annotated[A | B, Field(discriminator="kind")]`. Backend validates at the API boundary; column stays JSON.

**When to use:** Any domain with a `kind`-discriminated row + structured per-kind params (future: `frequency_budget`, planner block kinds, etc.). NEW repo convention — first instance.
**Source:** 07-01-SUMMARY.md (patterns-established)

---

### Per-type `model_validator` for required-field-by-discriminator
`RuleParams._check_per_type_required` enforces `no_meetings_before` requires `end_time`, `protect_block` requires both + end > start, etc. Error messages include the discriminator name so test assertions can substring-match.

**When to use:** Whenever the discriminator implies different required fields. The substring-matchable error message is the testing contract.
**Source:** 07-01-SUMMARY.md (patterns-established)

---

### Soft-delete via `DELETE → archive_<entity>()`; no hard-delete exposed
Service exposes only `archive_*`; status reads through optional `?status=` query param.

**When to use:** Any user-owned entity where lifecycle history matters. Mirrors `goals.status`.
**Source:** 07-01-SUMMARY.md (patterns-established)

---

### Modal outer-shell + inner-component split (modal-with-fresh-mount-when-open)
`Outer`: `if (!open) return null; return <Inner ... />`. `Inner` initializes state from props in `useState` initializers. Each open is a fresh mount; no effect-based reset.

**When to use:** Any modal that takes prop-driven initial state and needs `--max-warnings 0` lint compliance with `react-hooks/set-state-in-effect`.
**Source:** 07-02-SUMMARY.md (patterns-established)

---

### React Query hook returning `{data, loading, isError, refetch, ...mutations}` with `onMutate/onError/onSettled` optimistic-revert
Snapshot prev list in `onMutate`, `setQueryData` to optimistic value, restore from snapshot in `onError`, `invalidate` in `onSettled`.

**When to use:** Any mutation where the user expects instant feedback (toggles, deletes). Used here for pill toggle (`update`) and archive (`archive`).
**Source:** 07-02-SUMMARY.md (patterns-established)

---

### Composite `(user_id, status)` index for the soft-delete hot path
List queries always filter by both; index supports the read directly.

**When to use:** Any soft-delete domain where the active subset is the dominant read.
**Source:** 07-01-SUMMARY.md (tech-stack patterns)

---

### Test-password as module constant with dual pragma on the literal line
`_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret` — both Bandit (S105) and `detect-secrets` (allowlist) pragmas live on the same line as the literal, invariant under `ruff format`.

**When to use:** Test files that POST credentials and need to survive both linters and pre-commit format passes.
**Source:** 07-01-SUMMARY.md (Deviations §2)

---

### Paper MCP audit document structure
Per-surface heading (Tokens audited / Implementation source / Status / Notes) + Reconciliation log table + Sign-off checklist. Reconciliation patches commit atomically, separate from the audit-document commit.

**When to use:** Every UI phase that includes a `paper.design` conformance gate (Phases 6, 7, 8, 10, 11 per ROADMAP).
**Source:** 07-03-SUMMARY.md (patterns-established)

---

## Surprises

### `alembic heads` returned a different revision than the plan's stated parent
Plan said `down_revision = "tz_users_2605"`; the actual head was `rcmp_rollups_2605` (a data-migration applied after the tz_users column add).

**Impact:** Caught early — plan explicitly instructed `alembic heads` verification. Without that instruction, the migration would have created two heads and broken `alembic upgrade head` for everyone. Strong evidence that "trust but verify" prompts in plans pay off.
**Source:** 07-01-SUMMARY.md (Deviations §1)

---

### `ruff format` silently broke a `detect-secrets` pragma by reflowing the comment
The pragma was placed at end-of-block; format pushed it down a line, separating it from the literal it was suppressing. Pre-commit then blocked the commit with no obvious cause.

**Impact:** Wasted a commit-debug cycle. Lesson now codified: pragma + literal must live on the same line, invariant under format.
**Source:** 07-01-SUMMARY.md (Deviations §2)

---

### Paper MCP Plan 03 took ~10 minutes with only 1 reconciliation needed
Anticipated as a meaningful design review pass; in practice, because Plan 02 used only UI-SPEC tokens (which derive from validated sketches), only the kind-tabs accent-gold deviation needed patching. Seven other deviations were accepted with rationale.

**Impact:** Validates the UI-SPEC-from-sketches workflow — front-loading token discipline in the UI spec drastically shortens the conformance pass. Phase 7 total execution time was ~25 + 30 + 10 ≈ 65 min across 3 plans.
**Source:** 07-03-SUMMARY.md

---

### Code review surfaced 3 critical findings (CR-01/02/03) that VERIFICATION required closing before pass
Mid-phase code review caught: (CR-01) archived guidelines refetched into the active list, (CR-02) `GuidelineUpdate` allowed kind/params drift, (CR-03) `setattr` loop with no field allowlist.

**Impact:** Backend test count went from 11 (planned) to 14 (after CR fixes). VERIFICATION explicitly checks for "Critical findings from code review fixed" as Truth #8 — code review is now a *required* gate, not a courtesy pass.
**Source:** 07-VERIFICATION.md (Truth #8)
