# Task 3 Report: Day Planner Learning Context

## Scope completed

Implemented Task 3 inside the requested worktree and kept the diff narrow:

- `backend/app/ai/day_planner.py`
- `backend/tests/test_day_planner.py`
- `backend/app/domains/learnings/service.py`
- `backend/app/ai/extraction.py`

The supporting change was the smallest one that matched the brief: I moved the active-learnings query logic behind a learnings-service helper and left the existing extraction helper as a thin pass-through so Task 2 behavior stayed intact without duplicating logic.

## TDD flow followed

### 1. Added the failing test first

Added `test_day_planner_prompt_includes_active_learnings` to `backend/tests/test_day_planner.py`.

### 2. Verified the red state

First attempt with the brief's `venv/bin/pytest` command could not run in this worktree because there is no local `venv/` directory here. I reran the same focused test with the existing repo backend virtualenv:

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/test_day_planner.py::test_day_planner_prompt_includes_active_learnings -q
```

Observed red result before implementation:

- `AttributeError: module 'app.domains.learnings.service' has no attribute 'active_learnings_context'`

That was the expected missing seam from the brief: planner code had no service-level learnings helper to call yet.

## Implementation

### Planner context

In `backend/app/ai/day_planner.py`:

- added the brief's scheduling heuristic line about using relevant learnings gently
- added a planner-only `_get_active_learnings_context(...)` formatter
- appended a `Relevant learnings:` block to the planner prompt after recent feedback context
- kept the learnings import late-bound inside the helper so the service boundary is easy to patch and matches the brief's expected call site

### Supporting service wrapper

In `backend/app/domains/learnings/service.py`:

- added `active_learnings_context(db, user_id, limit=8)`
- moved the active-learning query and recent-evidence shaping there
- kept the output shape aligned with the Task 2 prompt context

### Task 2 compatibility

In `backend/app/ai/extraction.py`:

- kept `_active_learnings_context(...)`
- changed it to delegate to the new learnings-service helper

That kept the change minimal while avoiding duplicate query logic across planner and extraction.

## Verification

Focused planner test after implementation:

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/test_day_planner.py::test_day_planner_prompt_includes_active_learnings -q
```

Result:

- `1 passed`

Focused supporting regression check:

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/domains/test_learnings.py::test_active_learnings_context_excludes_archived_items -q
```

Result:

- `1 passed`

## Constraints respected

- Worked only in `/Users/arampalli/code/misc/jarvis/.worktrees/reflect-learnings`
- Did not touch frontend files
- Did not revert or disturb Task 1 or Task 2 work
- Kept the implementation minimal and aligned with existing backend patterns

## Commit

Committed after verification for the scoped Task 3 changes.

---

## 2026-07-02 review-fix follow-up

Addressed the Task 3 review findings with a minimal follow-up in the same scoped files:

- made `active_learnings_context(..., limit=...)` optional in `backend/app/domains/learnings/service.py` so callers can request uncapped results with `limit=None`
- updated `backend/app/ai/extraction.py` to call the learnings-service helper directly and keep extraction uncapped
- added a deterministic token-overlap filter in `backend/app/ai/day_planner.py` so only learnings that match the built day-plan context are serialized, and the `Relevant learnings` section is omitted when nothing matches
- updated `backend/tests/test_day_planner.py` to include one relevant and one irrelevant active learning and assert that only the relevant item reaches the prompt
- updated `backend/tests/domains/test_learnings.py` to import `active_learnings_context` from the learnings service directly

Focused verification command:

```bash
backend/.venv/bin/pytest backend/tests/test_day_planner.py backend/tests/domains/test_learnings.py
```

Output summary:

- `24 passed`
- `1 warning` (`datetime.utcnow()` deprecation in `backend/app/ai/day_planner.py`, pre-existing and out of scope for this review fix)

## 2026-07-02 review-fix stale-feedback regression

Addressed the remaining Task 3 review findings in the scoped planner files:

- changed planner learning relevance matching to use only the day-specific prompt context built before recent feedback is appended
- kept same-day sleep context eligible for matching by carrying it in the dedicated learning-match context
- replaced `datetime.utcnow()` in the recent-feedback helper with `datetime.now(timezone.utc)` so the focused test run is warning-free
- extended the planner regression test so recent feedback mentions the irrelevant grocery learning while the current day still only matches the short-start learning

Focused verification command:

```bash
backend/.venv/bin/pytest backend/tests/test_day_planner.py -q
```

Output summary:

- `13 passed in 0.48s`
- `0 warnings`

## 2026-07-02 task-review follow-up 2

Addressed the remaining Task 3 review gaps without broadening scope:

- changed recent planner feedback serialization to emit `created_at` as a full UTC ISO timestamp instead of a date-only field
- added a focused regression test that proves sleep context alone can make a learning relevant to the planner prompt
- added a focused regression test for `_get_recent_feedback(...)` UTC timestamp serialization

Focused verification command:

```bash
backend/.venv/bin/pytest backend/tests/test_day_planner.py -q
```

Output summary:

- `15 passed in 0.62s`
- `0 warnings`

## 2026-07-02 task-review follow-up 3

Addressed the last remaining Task 3 review item:

- normalized timezone-aware feedback timestamps with `astimezone(timezone.utc)` before serialization
- kept naive timestamps treated as UTC for SQLite-backed local rows
- added a focused regression test that exercises a non-UTC aware audit timestamp through a mocked audit row, since the SQLite test fixture drops timezone offsets on round-trip

Focused verification command:

```bash
backend/.venv/bin/pytest backend/tests/test_day_planner.py -q
```

Output summary:

- `16 passed in 0.67s`
- `0 warnings`

## 2026-07-02 task-review follow-up 4

Addressed the final query-shape concern from Task 3 review:

- changed the recent-feedback cutoff comparison to use naive UTC, matching the `AiAuditLog.created_at` column shape
- kept UTC normalization at serialization time for both naive and aware timestamps

Focused verification command:

```bash
backend/.venv/bin/pytest backend/tests/test_day_planner.py -q
```

Output summary:

- `16 passed in 0.64s`
- `0 warnings`
