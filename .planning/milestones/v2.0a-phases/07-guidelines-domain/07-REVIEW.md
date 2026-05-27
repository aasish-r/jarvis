---
phase: 07-guidelines-domain
reviewed: 2026-05-22T00:00:00Z
depth: standard
files_reviewed: 18
files_reviewed_list:
  - backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py
  - backend/app/domains/guidelines/__init__.py
  - backend/app/domains/guidelines/models.py
  - backend/app/domains/guidelines/router.py
  - backend/app/domains/guidelines/schemas.py
  - backend/app/domains/guidelines/service.py
  - backend/app/main.py
  - backend/tests/conftest.py
  - backend/tests/domains/test_guidelines.py
  - frontend/src/App.tsx
  - frontend/src/__tests__/Guidelines.test.tsx
  - frontend/src/api/guidelines.ts
  - frontend/src/components/DowChipPicker.tsx
  - frontend/src/components/GuidelineCard.tsx
  - frontend/src/components/GuidelineModal.tsx
  - frontend/src/hooks/useGuidelines.ts
  - frontend/src/pages/Guidelines.tsx
  - frontend/src/types/api.ts
findings:
  critical: 3
  warning: 9
  info: 3
  total: 15
status: issues_found
---

# Phase 07: Code Review Report

**Reviewed:** 2026-05-22
**Depth:** standard
**Files Reviewed:** 18
**Status:** issues_found

## Summary

Phase 7 ships the Guidelines domain end-to-end: ORM model + migration, service/router, Pydantic v2 discriminated-union schemas, and a full React page (cards, modal, picker, hook, types, tests). The backend layer is well-structured (user-scoping is correct in every query, soft-delete works, kind/params alignment is enforced on create), and the frontend is competently built with optimistic updates and accessible markup.

That said, there are three real BLOCKERs:

1. The frontend `listGuidelines()` call does not pass `status=active`, so archived guidelines are returned to the UI and rendered alongside active ones — and crucially, after archive's optimistic remove, the `onSettled: invalidate` refetch re-pulls the archived guideline back into view. The DELETE endpoint becomes user-visibly broken.
2. `GuidelineUpdate` accepts `kind` as a patchable field but has no model validator enforcing kind/params alignment — a PATCH `{"kind": "rule"}` against a `time_budget` row silently corrupts the row, leaving `params.kind == "time_budget"` while top-level `kind == "rule"`.
3. The migration's `is_hard` column has `server_default=sa.text("0")` but the column type is SQLAlchemy `Boolean`. SQLite stores this fine, but `server_default=sa.text("0")` is fragile in cross-dialect projects; more importantly, the migration's `params` column has `nullable=False` with no server_default, so any existing-row backfill or non-ORM insert will fail. The bigger correctness issue: the migration declares the column type `sa.JSON()` while the model uses `sqlalchemy.dialects.sqlite.JSON` — the dialect-specific type is fine at runtime but means migration-tooling type comparisons (alembic --autogenerate) will perpetually flag drift.

Additional warnings cover schema gaps (no max on `target_minutes`, no validator stripping irrelevant time fields per rule type), defensive frontend silent-corrections (DowChipPicker's `safeMask` masks bugs), and one misleading test description.

## Critical Issues

### CR-01: Frontend fetches archived guidelines and renders them as active

**File:** `frontend/src/api/guidelines.ts:8-11`, `frontend/src/hooks/useGuidelines.ts:19-22`, `frontend/src/pages/Guidelines.tsx:52-61`

**Issue:** `listGuidelines()` calls `GET /api/guidelines` with no query string. The backend (`backend/app/domains/guidelines/router.py:27-34`) returns ALL guidelines when `status` is unset — including archived rows. The page treats the entire result set as the active list (the `total`, `budgetCount`, `ruleCount` counters and the kind filter operate on `guidelines` directly), so archived guidelines render in the card list and inflate the filter pill counts.

The bug becomes user-visible on archive:
1. User clicks Archive → `archiveGuideline(id)` runs, `onMutate` optimistically removes the row from the cache.
2. `onSettled: invalidate` fires → React Query refetches `GET /api/guidelines` → backend returns the now-archived guideline back to the client.
3. The "archived" guideline reappears in the UI within ~100ms.

This makes the soft-delete feature broken from the user's perspective even though the backend is correct.

**Fix:**
```ts
// frontend/src/api/guidelines.ts
export async function listGuidelines(
  status: "active" | "archived" = "active",
): Promise<Guideline[]> {
  const res = await api.get<Guideline[]>("/guidelines", {
    params: { status },
  });
  return res.data;
}
```
And update the hook to bake the filter into the queryKey so future "archived view" support is trivial:
```ts
const QUERY_KEY = ["guidelines", "active"] as const;
const query = useQuery({
  queryKey: QUERY_KEY,
  queryFn: () => listGuidelines("active"),
});
```

### CR-02: `GuidelineUpdate` allows kind/params drift without re-validation

**File:** `backend/app/domains/guidelines/schemas.py:126-140`, `backend/app/domains/guidelines/service.py:40-46`

**Issue:** `GuidelineCreate` enforces `params.kind == kind` via `_check_kind_matches_params`. `GuidelineUpdate` has no equivalent validator and accepts `kind`, `params`, both, or neither as independent optional fields. The service's `update_guideline` then blindly does `setattr(guideline, key, value)` for every key in the patched dict.

Failure modes this allows:
1. PATCH `{"kind": "rule"}` against a `time_budget` row → top-level `kind` becomes `"rule"` while `params == {"kind": "time_budget", "category": ..., ...}`. Now any consumer keying off either `kind` field gets contradictory data.
2. PATCH `{"params": {"kind": "rule", "type": "protect_block", ...}}` against a `time_budget` row → `params` becomes a rule-shape but `kind == "time_budget"`. Phase 9/10/11 readers who switch on `kind` (per the locked consumer contract D-16) will mis-route the row.

This is silent data corruption that the API contract should prevent.

**Fix:** Add a model validator to `GuidelineUpdate` and forbid changing `kind` without supplying matching `params`:
```python
class GuidelineUpdate(BaseModel):
    # ...existing fields...

    @model_validator(mode="after")
    def _check_kind_matches_params(self) -> "GuidelineUpdate":
        if self.kind is not None and self.params is None:
            raise ValueError("Cannot change kind without providing matching params")
        if self.params is not None and self.kind is not None and self.params.kind != self.kind:
            raise ValueError(
                f"params.kind '{self.params.kind}' does not match top-level kind '{self.kind}'"
            )
        return self
```
And in the router's update path, also re-validate against the existing row's kind when only `params` is supplied:
```python
# backend/app/domains/guidelines/router.py update route
data = req.model_dump(exclude_unset=True)
if "params" in data and "kind" not in data and data["params"]["kind"] != guideline.kind:
    raise HTTPException(422, "params.kind does not match existing kind; supply both to change kind")
```

### CR-03: `update_guideline` does not coerce nested Pydantic params back to dict before write

**File:** `backend/app/domains/guidelines/service.py:40-46`, `backend/app/domains/guidelines/router.py:73-75`

**Issue:** The router calls `req.model_dump(exclude_unset=True)` then passes the resulting dict to `update_guideline`, which does `setattr(guideline, key, value)` for each entry. `model_dump()` does serialize nested BaseModel children to dicts, so `data["params"]` is a dict — that part works. But because nothing validates the structure of `params` against the row's `kind` (see CR-02), and because the JSON column accepts arbitrary serializable values, a malformed `params` payload — for example, a hand-crafted PATCH that bypasses the discriminated union by sending unknown extra keys — goes straight through.

Concretely: Pydantic v2 by default ignores extra fields (default `extra="ignore"`), so `{"params": {"kind": "time_budget", "category": "deep_work", "target_minutes": 60, "period": "daily", "evil_extra": "..."}}` validates to a clean TimeBudgetParams, but a `{"params": {"kind": "rule", "type": "protect_block", "start_time": "09:00", "end_time": "11:00"}}` PATCH against a `time_budget` row replaces params with a rule-shape while `kind` stays `"time_budget"` (the CR-02 corruption).

There is also a structural risk: `GuidelineUpdate` accepts `kind` and `status` (free-text Literal), but no allowlist filter exists in `update_guideline`. If future schema changes add a non-column field to `GuidelineUpdate` (e.g., a derived field), `setattr` will raise `AttributeError` at request time. Defensively whitelist the keys you write.

**Fix:**
```python
_UPDATABLE_FIELDS = {"kind", "params", "is_hard", "dow_mask", "status"}

async def update_guideline(db: AsyncSession, guideline: Guideline, data: dict) -> Guideline:
    for key, value in data.items():
        if key not in _UPDATABLE_FIELDS:
            continue
        setattr(guideline, key, value)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline updated id=%s user=%s", guideline.id, guideline.user_id)
    return guideline
```
Combined with the CR-02 validator, this closes the corruption path.

## Warnings

### WR-01: Migration declares `sa.JSON()` while model uses `sqlalchemy.dialects.sqlite.JSON`

**File:** `backend/alembic/versions/2026_05_22_guidelines_2607_add_guidelines_table.py:39`, `backend/app/domains/guidelines/models.py:5`

**Issue:** Migration uses generic `sa.JSON()`, model imports `from sqlalchemy.dialects.sqlite import JSON`. At runtime under SQLite both compile to a TEXT column, but `alembic --autogenerate` will repeatedly flag a type-comparison drift, and a future move to a Postgres test target will diverge (generic JSON → Postgres JSON, dialect-specific would need switching). Pick one: either use the dialect-specific JSON in the migration (uncommon for portability) or use generic `sa.JSON` in the model.

**Fix:** Switch the model to generic JSON to match the migration:
```python
from sqlalchemy import JSON
# remove: from sqlalchemy.dialects.sqlite import JSON
```

### WR-02: `_check_per_type_required` does not strip irrelevant fields

**File:** `backend/app/domains/guidelines/schemas.py:53-83`

**Issue:** `RuleParams` accepts both `start_time` and `end_time` for every type. The validator only enforces the *required* field per type — but it does not reject or strip the irrelevant one. So `{"kind":"rule","type":"no_meetings_before","start_time":"09:00","end_time":"11:00"}` validates and stores `start_time` even though it's meaningless for that rule. Phase 9/10/11 consumers downstream may read it and mis-schedule.

**Fix:** Either reject irrelevant fields explicitly, or null them out in the validator:
```python
if self.type == "no_meetings_before":
    self.start_time = None  # irrelevant for this type
elif self.type == "no_meetings_after":
    self.end_time = None
```

### WR-03: `TimeBudgetParams.target_minutes` has no upper bound

**File:** `backend/app/domains/guidelines/schemas.py:49`

**Issue:** `target_minutes: int = Field(gt=0)` allows arbitrary large integers (e.g. 10⁹). If any frontend chart aggregates these, it could blow display layouts; if the value is summed against actual minutes spent, division/percentage math produces extreme results. A weekly target above ~10080 (minutes in a week) is non-sensical.

**Fix:**
```python
target_minutes: int = Field(gt=0, le=10080)  # weekly maximum
```

### WR-04: `update_guideline` PATCH-without-fields wastes a write

**File:** `backend/app/domains/guidelines/service.py:40-46`, `backend/app/domains/guidelines/router.py:62-75`

**Issue:** If a user PATCHes with an empty body `{}`, `req.model_dump(exclude_unset=True)` returns `{}`, the loop is a no-op, but `db.flush()` and `db.refresh()` still run. Worse, because `updated_at` has `onupdate=func.now()` on the model, the no-op write *does* bump `updated_at` even when nothing changed, polluting audit history.

**Fix:** Short-circuit when data is empty:
```python
if not data:
    return guideline
```

### WR-05: `DowChipPicker` silently masks an invalid mask instead of failing loud

**File:** `frontend/src/components/DowChipPicker.tsx:31`

**Issue:** `const safeMask = mask.length === 7 ? mask : "-------";` papers over a real bug — if the parent ever passes a mask with the wrong length (e.g. backend regression that drops dow_mask validation), the UI silently displays "no days selected." The user then "fixes" it by clicking chips, sending a now-different mask back to the server. Per the project's "fail loud, not silent" memory entry (kcal computation pattern), this should surface.

**Fix:**
```ts
if (mask.length !== 7) {
  console.error(`DowChipPicker received invalid mask: ${mask}`);
  // either throw or render an error state
}
```

### WR-06: Page filter pills count archived guidelines once `status=active` is fixed (CR-01 follow-up)

**File:** `frontend/src/pages/Guidelines.tsx:52-56`

**Issue:** Currently `total`, `budgetCount`, `ruleCount` are computed off `guidelines` (which today incorrectly includes archived — see CR-01). Once CR-01 is fixed and only active guidelines come back, the counts will be correct. But this calculation will need updating again when an "archived view" lands. Make the intent explicit now.

**Fix:** Filter `guidelines` to active status defensively, or rename the variable to `activeGuidelines` once the API filters correctly. This is bookkeeping ahead of WR-06.

### WR-07: `GuidelinePatch` includes `status` but UI never sends it

**File:** `frontend/src/types/api.ts:603-609`, `frontend/src/components/GuidelineModal.tsx:171-213`

**Issue:** Type `GuidelinePatch` has a `status?: GuidelineStatus` field, but the UI provides no path to unarchive. The Page's archive flow is one-way. If the user archives by mistake, they have no recovery — the type field is dead surface area until restore-UI lands.

**Fix:** Either ship a minimal "Archived" tab + Restore action in this phase, or remove the dead surface area now and add it back when implementing restore. Document the gap in the phase summary if you defer.

### WR-08: Modal backdrop click discards in-progress user input without confirmation

**File:** `frontend/src/components/GuidelineModal.tsx:250-253`

**Issue:** The full-screen backdrop's `onClick={onClose}` immediately discards the entire form when the user accidentally taps outside the modal. Combined with no draft-save, this is a real UX failure for forms with multiple inputs (especially the rule branches). Most modal patterns either skip the backdrop close, confirm before discarding, or restrict it to "click started AND ended on backdrop."

**Fix:** Either remove the backdrop close entirely or guard it:
```tsx
const handleBackdropClick = (e: React.MouseEvent) => {
  if (e.target === e.currentTarget && Object.keys(errors).length === 0) {
    onClose();
  }
};
```

### WR-09: Test description mismatches assertion in `Archive overflow triggers window.confirm`

**File:** `frontend/src/__tests__/Guidelines.test.tsx:269-293`

**Issue:** The `it("Archive overflow triggers window.confirm and onArchive", ...)` test description claims confirm is invoked, but the test inline-comment admits "the card simply calls onArchive()" and never asserts on `confirmSpy`. The spy is created and immediately restored without being called. The next test (lines 295-316) is also confusing — it constructs a parent-side wrapper that calls confirm and then expects the wrapper not to fire — but that's testing the wrapper, not the card. Both tests should either be deleted or rewritten to actually test the card's contract (which is "click Archive menu item → onArchive() is called once, no confirm at this layer").

**Fix:** Either delete the misleading description or assert what's actually true:
```ts
it("Archive overflow item invokes onArchive without prompting", () => {
  // ... existing setup ...
  expect(onArchive).toHaveBeenCalledTimes(1);
  // Card delegates confirm to its parent; assert it does NOT prompt itself:
  expect(window.confirm).not.toHaveBeenCalled();
});
```

## Info

### IN-01: `__init__.py` reads as empty due to file-listing artifact

**File:** `backend/app/domains/guidelines/__init__.py`

**Issue:** Read returned a "shorter than offset 1" warning, suggesting the file is empty or zero-length. Other domains (`tasks`, `goals`) follow the empty-init convention so this is consistent. Just confirm the file exists and is committed; an absent `__init__.py` would break package discovery.

**Fix:** None needed if the file is intentionally empty. Verify with `ls -la` in CI.

### IN-02: Service `list_guidelines` lacks ordering — listing order is non-deterministic

**File:** `backend/app/domains/guidelines/service.py:11-21`

**Issue:** No `order_by` clause. SQLite returns rows in insertion order *most* of the time, but it's not contractually guaranteed. The frontend renders the list directly, so order shifts will be user-visible after schema changes or compactions.

**Fix:**
```python
stmt = select(Guideline).where(Guideline.user_id == user_id).order_by(Guideline.created_at.desc())
```

### IN-03: `archive_guideline` is a misleading name when the function only flips a status string

**File:** `backend/app/domains/guidelines/service.py:49-55`

**Issue:** The function name suggests an archive-related side effect (e.g. moving to a separate table, emitting an audit event), but the body is a one-line `status = "archived"`. Compare to other domains where archive is more involved. Consider renaming to `set_status_archived` or `soft_delete_guideline` for clarity, or accept this as fine because the docstring is explicit.

**Fix:** None required; raise the bar by adding an audit-log emission if Phase 9/10/11 require it.

---

_Reviewed: 2026-05-22_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
