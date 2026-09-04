# Health Quick-Add Extraction and Manual Merge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore manual issue merging and require quick-add text to be extracted into editable health fields before an occurrence is saved.

**Architecture:** Add a no-write quick-add extraction endpoint beside the existing occurrence endpoint. The UI first sends the raw text for conservative LLM extraction, displays the returned fields for editing, then saves the edited payload through the existing quick-add merge flow. The existing merge dialog remains the manual correction path for already-saved duplicates.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic v2, LiteLLM, React, TypeScript, Vitest, pytest.

## Global Constraints

- Extract only patient-stated facts; leave unstated fields null and never diagnose or infer causes.
- Extraction failure returns a usable fallback containing the entered issue name, so it never prevents logging.
- A user must review and may edit every extracted occurrence field before save.
- Existing automatic quick-add merge behavior and manual reversible merges both remain available.
- No migration or dependency is required.

---

### Task 1: No-write quick-add extraction API

**Files:**
- Modify: `backend/app/domains/health/schemas.py`
- Modify: `backend/app/domains/health/similarity.py`
- Modify: `backend/app/domains/health/occurrence_router.py`
- Test: `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**
- Produces `HealthQuickAddExtraction`, with optional structured occurrence fields and an `issue_name`.
- Produces `POST /api/health/occurrences/extract`, accepting `{domain, text}` and returning `HealthQuickAddExtraction`.

- [ ] **Step 1: Write the failing API test**

```python
async def test_quick_add_extracts_editable_fields(client, auth_headers, monkeypatch):
    monkeypatch.setattr(..., "extract_health_quick_add", fake_extractor)
    response = await client.post("/api/health/occurrences/extract", json={"domain": "physical", "text": "Legs swelling after workout"})
    assert response.json() == {"issue_name": "Leg swelling", "body_area": "legs", "user_context": "after workout", ...}
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -k extract -q`

- [ ] **Step 3: Add the extraction schema, conservative LLM prompt, fallback, and route**

```python
async def extract_health_quick_add(domain: str, text: str) -> HealthQuickAddExtraction:
    # LLM fields are optional; on failure return HealthQuickAddExtraction(issue_name=text)
```

- [ ] **Step 4: Re-run the focused backend test**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py -k extract -q`

### Task 2: Review-before-save quick-add UI

**Files:**
- Modify: `frontend/src/types/health.ts`
- Modify: `frontend/src/api/health.ts`
- Modify: `frontend/src/components/HealthQuickLog.tsx`
- Test: `frontend/src/__tests__/components/HealthQuickLog.test.tsx`

**Interfaces:**
- Consumes `extractHealthQuickAdd(domain, text)` before `createHealthOccurrence(payload)`.
- Shows editable issue, date, time, duration, severity, body area, impact, related details, context, interventions, response, and notes.

- [ ] **Step 1: Write failing UI tests**

```tsx
extractHealthQuickAddMock.mockResolvedValue({ issue_name: "Leg swelling", body_area: "legs", user_context: "after workout" });
fireEvent.click(screen.getByRole("button", { name: "Review details" }));
expect(await screen.findByDisplayValue("legs")).toBeVisible();
fireEvent.change(screen.getByLabelText("Body area"), { target: { value: "both calves" } });
fireEvent.click(screen.getByRole("button", { name: "Save issue" }));
expect(createHealthOccurrenceMock).toHaveBeenCalledWith(expect.objectContaining({ body_area: "both calves" }));
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx`

- [ ] **Step 3: Add two UI states**

```tsx
// Draft: raw-text input + “Review details”.
// Review: editable extracted values + “Save issue”; preserve values after a failed save.
```

- [ ] **Step 4: Re-run the focused frontend test**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx`

### Task 3: Restore manual merge on issue cards

**Files:**
- Modify: `frontend/src/components/HealthIssueCard.tsx`
- Test: `frontend/src/__tests__/components/HealthIssueCard.test.tsx`

**Interfaces:**
- `HealthIssueCard` renders `HealthMergeDialog` for its issue after **Merge or reverse** is chosen.
- A completed merge calls the existing `onChanged` callback.

- [ ] **Step 1: Write the failing card test**

```tsx
fireEvent.click(screen.getByRole("button", { name: "Merge or reverse" }));
expect(await screen.findByRole("dialog", { name: "Merge health issues" })).toBeVisible();
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthIssueCard.test.tsx`

- [ ] **Step 3: Restore the existing dialog import, state, and button**

```tsx
const [mergeOpen, setMergeOpen] = useState(false);
{mergeOpen && <HealthMergeDialog issue={issue} onClose={() => setMergeOpen(false)} onChanged={refresh} />}
```

- [ ] **Step 4: Re-run the focused card test**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthIssueCard.test.tsx`

### Task 4: Verification and browser smoke test

**Files:**
- Modify only when a verification failure identifies a defect.

- [ ] **Step 1: Run health backend tests and required backend lint**

Run: `cd backend && uv run pytest tests/domains/test_health_occurrences.py tests/domains/test_health_merges.py -q && uv run ruff check . && uv run ruff format --check .`

- [ ] **Step 2: Run focused frontend tests and lint**

Run: `cd frontend && npm test -- --run src/__tests__/components/HealthQuickLog.test.tsx src/__tests__/components/HealthIssueCard.test.tsx && npm run lint`

- [ ] **Step 3: Browser-verify `/fitness?tab=issues`**

Enter `legs swelling after workout`, review the extracted body area/context, edit one field, save it, and open **Merge or reverse** on an issue card.

- [ ] **Step 4: Inspect the scoped diff**

Run: `git diff --check -- backend/app/domains/health frontend/src/api/health.ts frontend/src/types/health.ts frontend/src/components/HealthQuickLog.tsx frontend/src/components/HealthIssueCard.tsx`
