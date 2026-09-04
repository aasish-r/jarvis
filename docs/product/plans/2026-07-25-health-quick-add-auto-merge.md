# Health Quick-Add Automatic Merge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save health quick-add entries into the right existing issue automatically when the LLM is confident, or request one focused choice when it is not.

**Architecture:** The occurrence endpoint remains the only write boundary. It resolves exact matches deterministically, asks a small health-specific LLM judge only for new names, and either saves, atomically creates then merges, or returns a no-write review response. Quick add renders that review response as an inline two-button notice.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, LiteLLM, React, TypeScript, Vitest, pytest.

## Global Constraints

- Compare only active same-user, same-domain issues.
- Exact normalized-name and alias matches bypass the LLM.
- A valid automatic merge preserves the destination name and category and creates an existing reversible merge record.
- Invalid or failed LLM classification falls back to a separate issue; it never blocks logging.
- No database migration or dependency is required.

---

### Task 1: Backend resolution contract

**Files:**
- Modify: `backend/app/ai/schemas.py`
- Create: `backend/app/domains/health/similarity.py`
- Modify: `backend/app/domains/health/schemas.py`
- Modify: `backend/app/domains/health/occurrences.py`
- Test: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Produces `HealthSimilarityDecision(action: Literal["auto_merge", "review", "separate"], candidate_issue_id: str | None)`.
- Produces `resolve_quick_add(db, user_id, payload) -> HealthOccurrenceCreateResult | HealthOccurrenceReview`.
- Consumes existing `create_occurrence()` and `merge_issues()` without modifying their manual-merge semantics.

- [ ] **Step 1: Write failing backend tests**

```python
async def test_quick_add_auto_merges_high_confidence_match(db, sample_user):
    result = await resolve_quick_add(db, sample_user.id, HealthOccurrenceCreate(...))
    assert result.status == "saved"
    assert result.merge is not None

async def test_quick_add_review_writes_nothing(db, sample_user):
    result = await resolve_quick_add(db, sample_user.id, HealthOccurrenceCreate(...))
    assert result.status == "review"
    assert result.candidate.display_name == "Headache"
```

- [ ] **Step 2: Run the focused tests and confirm they fail**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -k quick_add -v`

- [ ] **Step 3: Implement the smallest resolver**

```python
if exact_issue or payload.issue_id or payload.merge_resolution == "separate":
    return await save_occurrence(...)
decision = await judge_health_similarity(...)
if decision.action == "review":
    return HealthOccurrenceReview(candidate=...)
issue, occurrence = await create_occurrence(...)
if decision.action == "auto_merge":
    merge = await merge_issues(..., issue.id, decision.candidate_issue_id, candidate.display_name, candidate.primary_category)
return HealthOccurrenceSaved(issue=issue, occurrence=occurrence, merge=merge)
```

- [ ] **Step 4: Run focused backend tests and format**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -k quick_add -v && uv run ruff check . && uv run ruff format .`

### Task 2: Occurrence API response

**Files:**
- Modify: `backend/app/domains/health/occurrence_router.py`
- Test: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Consumes `resolve_quick_add()`.
- Returns `{status: "saved", issue, occurrence, merge}` or `{status: "review", candidate}` from `POST /api/health/occurrences`.

- [ ] **Step 1: Extend the failing API tests**

```python
response = await client.post("/api/health/occurrences", json=payload)
assert response.json()["status"] == "review"
```

- [ ] **Step 2: Wire the route to the resolver**

```python
result = await resolve_quick_add(db, current_user.id, payload)
return result
```

- [ ] **Step 3: Run focused backend tests**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -v`

### Task 3: Quick-add review UI and manual flow removal

**Files:**
- Modify: `frontend/src/types/health.ts`
- Modify: `frontend/src/api/health.ts`
- Modify: `frontend/src/components/HealthQuickLog.tsx`
- Modify: `frontend/src/components/HealthIssueCard.tsx`
- Delete: `frontend/src/components/HealthMergeDialog.tsx`
- Modify: `frontend/src/__tests__/components/HealthQuickLog.test.tsx`
- Modify: `frontend/src/__tests__/components/HealthIssueCard.test.tsx`
- Delete: `frontend/src/__tests__/components/HealthMergeDialog.test.tsx`

**Interfaces:**
- Consumes the `HealthQuickAddResult` union from the occurrence API.
- Sends `issue_id` after **Use existing issue** and `merge_resolution: "separate"` after **Save separately**.

- [ ] **Step 1: Write failing quick-add tests**

```tsx
createHealthOccurrenceMock.mockResolvedValue({ status: "review", candidate: { id: "headache", display_name: "Headache" } });
fireEvent.click(screen.getByRole("button", { name: "Save issue" }));
expect(await screen.findByText("Is this the same as Headache?")).toBeVisible();
```

- [ ] **Step 2: Render the two-action inline notice and resubmit only on choice**

```tsx
{review && <div role="status">Is this the same as {review.display_name}?
  <button onClick={() => void save(review.id)}>Use existing issue</button>
  <button onClick={() => void save(undefined, "separate")}>Save separately</button>
</div>}
```

- [ ] **Step 3: Remove the `Merge or reverse` button and dialog import/state**

```tsx
// HealthIssueCard retains issue and occurrence editing only.
```

- [ ] **Step 4: Run focused frontend tests and lint**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx src/__tests__/components/HealthIssueCard.test.tsx && npm run lint`

### Task 4: Final verification

**Files:**
- Modify only files from Tasks 1-3 when verification reveals a defect.

- [ ] **Step 1: Run backend tests and required linters**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py && uv run ruff check . && uv run ruff format .`

- [ ] **Step 2: Run frontend tests and lint**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx src/__tests__/components/HealthIssueCard.test.tsx && npm run lint`

- [ ] **Step 3: Inspect the scoped diff**

Run: `git diff --check && git diff -- backend/app/ai/schemas.py backend/app/domains/health frontend/src/components/HealthQuickLog.tsx frontend/src/components/HealthIssueCard.tsx`
