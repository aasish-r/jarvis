# LLM Confidence Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save valid LLM extraction items with confidence `>= 0.70`; stage only uncertain interpretations in the existing bell review flow.

**Architecture:** Add confidence to every `ExtractedItem` and persist it only for staged suggestions. A shared Suggestions service decides whether to materialize or stage each item; Fitness, Journal, and Telegram call it after their existing enrichment/deduplication work.

**Tech Stack:** Python, FastAPI, SQLAlchemy async, Alembic, Pydantic v2, pytest, React, TypeScript.

**Spec:** `docs/superpowers/specs/2026-09-03-llm-confidence-gate-design.md`

## Global Constraints

- Use `confidence >= 0.70`; legacy missing confidence never auto-saves.
- Do not add dependencies, settings, a review UI, or a domain-specific threshold.
- Keep writes user-scoped; health writes use factual `create_occurrence()` validation.
- Retry invalid structured LLM output once with original text and its validation error. Never loop or send malformed JSON to the bell.
- Before each commit run backend Ruff check/format and frontend lint.

---

### Task 1: Add confidence and a bounded structured-output repair

**Files:**

- Modify: `backend/app/ai/schemas.py`, `backend/app/ai/prompts.py`, `backend/app/ai/llm.py`, `backend/app/domains/suggestions/models.py`, `backend/app/domains/suggestions/schemas.py`
- Create: `backend/alembic/versions/2026_09_03_add_suggestion_confidence.py`
- Test: `backend/tests/ai/test_llm.py`, `backend/tests/ai/test_extraction_confidence.py`, `backend/tests/domains/test_suggestions.py`

**Interfaces:**

- Produces `ExtractedItem.confidence: float` constrained by `Field(ge=0, le=1)` and nullable `Suggestion.confidence`.
- `SuggestionResponse` exposes `confidence: float | None` without removing current fields.

- [ ] **Step 1: Write failing tests**

```python
def test_extracted_item_rejects_invalid_confidence():
    with pytest.raises(ValidationError):
        ExtractedItem(type="weight", body_text="92.6kg", parsed_data={}, confidence=1.1)

async def test_complete_repairs_bad_json_once(mock_acompletion):
    mock_acompletion.side_effect = [response("not json"), response(valid_weight_json)]
    result = await client.complete("Weight is 92.6kg", response_model=FullExtractionResult)
    assert result.items[0].confidence == 0.9
    assert mock_acompletion.await_count == 2
```

- [ ] **Step 2: Run failing tests**

Run: `cd backend && uv run pytest tests/ai/test_llm.py tests/ai/test_extraction_confidence.py -q`

Expected: FAIL because no item confidence or structural repair exists.

- [ ] **Step 3: Implement the contract and repair**

```python
class ExtractedItem(BaseModel):
    type: str
    body_text: str
    parsed_data: dict = {}
    goal_id: str | None = None
    confidence: float = Field(ge=0, le=1)
```

Add a nullable migration/model column. Require `confidence` in the extraction prompt. In `LiteLLMClient.complete()`, catch `JSONDecodeError` and `ValidationError`, issue one corrected-JSON call that includes the original prompt and error, then raise if that second response is invalid.

- [ ] **Step 4: Verify and commit**

Run: `cd backend && uv run alembic upgrade head && uv run pytest tests/ai/test_llm.py tests/ai/test_extraction_confidence.py tests/domains/test_suggestions.py -q`

Expected: PASS; legacy suggestions serialize null confidence.

```bash
git add backend/app/ai backend/app/domains/suggestions backend/alembic/versions/2026_09_03_add_suggestion_confidence.py backend/tests/ai backend/tests/domains/test_suggestions.py
git commit -m "feat: add confidence to llm suggestions"
```

### Task 2: Centralize materialize-or-stage behavior

**Files:**

- Modify: `backend/app/domains/suggestions/service.py`, `backend/app/domains/health/journal.py`
- Test: `backend/tests/domains/test_suggestions.py`, `backend/tests/domains/test_health_occurrences.py`

**Interfaces:**

- Produces `materialize_or_stage_extracted_item(db, user_id, item, input_source_id) -> MaterializationOutcome`.
- `MaterializationOutcome` exposes `saved: bool`, `suggestion: Suggestion | None`, and direct record metadata.

- [ ] **Step 1: Write failing threshold tests**

```python
async def test_high_confidence_weight_saves_without_bell(db, user_id, source):
    outcome = await materialize_or_stage_extracted_item(db, user_id, weight_item(0.70), source.id)
    assert outcome.saved is True
    assert outcome.suggestion is None

async def test_low_confidence_weight_stages_bell_item(db, user_id, source):
    outcome = await materialize_or_stage_extracted_item(db, user_id, weight_item(0.69), source.id)
    assert outcome.saved is False
    assert outcome.suggestion.confidence == 0.69
```

- [ ] **Step 2: Run failing tests**

Run: `cd backend && uv run pytest tests/domains/test_suggestions.py tests/domains/test_health_occurrences.py -q`

Expected: FAIL because callers independently create suggestions or materialize records.

- [ ] **Step 3: Implement one boundary**

```python
AUTO_MATERIALIZE_CONFIDENCE = 0.70

async def materialize_or_stage_extracted_item(db, user_id, item, input_source_id):
    if item.confidence < AUTO_MATERIALIZE_CONFIDENCE:
        return MaterializationOutcome(suggestion=await create_suggestion(db, user_id, suggestion_data(item, input_source_id)))
    record = await materialize_extracted_item(db, user_id, item, input_source_id)
    return MaterializationOutcome(saved=True, record=record)
```

Reuse `MATERIALIZE_MAP`. Add only a narrow health adapter that constructs `HealthOccurrenceCreate` from parsed user-reported fields and calls `create_occurrence(..., source_type="journal", source_journal_id=input_source_id)`. Unknown types and a second malformed LLM response remain operational failures, never uneditable suggestions.

- [ ] **Step 4: Verify and commit**

Run: `cd backend && uv run pytest tests/domains/test_suggestions.py tests/domains/test_health_occurrences.py -q`

Expected: PASS for 0.70/0.69, legacy null confidence, and factual health attribution.

```bash
git add backend/app/domains/suggestions/service.py backend/app/domains/health/journal.py backend/tests/domains/test_suggestions.py backend/tests/domains/test_health_occurrences.py
git commit -m "feat: centralize llm confidence materialization"
```

### Task 3: Route all capture sources through the shared boundary

**Files:**

- Modify: `backend/app/domains/fitness/capture.py`, `backend/app/domains/fitness/schemas.py`, `backend/app/domains/journal/service.py`, `backend/app/domains/telegram/inbound.py`, `frontend/src/types/api.ts`, `frontend/src/pages/Fitness.tsx`
- Test: `backend/tests/domains/test_fitness_capture.py`, `backend/tests/domains/test_telegram.py`, `frontend/src/__tests__/pages/Fitness.test.tsx`

**Interfaces:**

- Consumes `materialize_or_stage_extracted_item()`.
- Fitness capture returns its existing `suggestions` plus direct `saved` records; React Query invalidates existing Fitness and bell keys.

- [ ] **Step 1: Write source-path tests**

```python
async def test_fitness_weight_at_70_is_saved_not_suggested(client, auth_headers, monkeypatch):
    response = await client.post("/api/fitness/capture", headers=auth_headers, json={"text": "Weight is 92.6kg", "source_type": "fitness_page"})
    assert response.json()["suggestions"] == []
    assert response.json()["saved"][0]["table"] == "weight"

async def test_telegram_weight_below_70_stages_suggestion(db, user):
    result = await process_message(db, user.id, "maybe 92.6", message_id=1, chat_id="1")
    assert result["committed"] == 0
    assert result["pending_suggestions"] == 1
```

- [ ] **Step 2: Run failing source tests**

Run: `cd backend && uv run pytest tests/domains/test_fitness_capture.py tests/domains/test_telegram.py -q`

Expected: FAIL because Fitness always stages and Telegram bypasses the shared decision.

- [ ] **Step 3: Replace each source loop**

```python
outcome = await materialize_or_stage_extracted_item(db, user_id, item, input_source.id)
if outcome.suggestion:
    pending.append(outcome.suggestion)
if outcome.saved:
    saved.append(outcome.record_summary)
```

Keep meal enrichment before this call, Journal deduplication before it, and Telegram idempotency/confirmation wording after it. Do not add a toast or bell entry for a direct save.

- [ ] **Step 4: Verify all relevant behavior and commit**

Run: `cd backend && uv run pytest tests/domains/test_fitness_capture.py tests/domains/test_telegram.py tests/domains/test_suggestions.py tests/domains/test_health_occurrences.py -q`

Run: `cd frontend && npm test -- --run src/__tests__/pages/Fitness.test.tsx && npm run lint && npm run build`

Expected: PASS; Fitness, Journal, Telegram, health, and task actions obey one threshold.

```bash
git add backend/app/domains/fitness backend/app/domains/journal/service.py backend/app/domains/telegram/inbound.py backend/tests frontend/src/types/api.ts frontend/src/pages/Fitness.tsx frontend/src/__tests__/pages/Fitness.test.tsx
git commit -m "feat: apply llm confidence gate to captures"
```

### Task 4: Browser acceptance check

**Files:**

- Test: authenticated local Fitness route.

- [ ] **Step 1: Verify the real UI flow**

Submit `Weight is 92.6kg` at `/fitness`; verify the weight view refreshes and the bell count does not increase. Then use a controlled extraction fixture below 0.70; verify its bell review appears. Check desktop/mobile plus console and network errors.

- [ ] **Step 2: Run final checks**

Run: `cd backend && uv run ruff check . && uv run ruff format .`

Run: `cd frontend && npm run lint && npm run build`

Expected: PASS.

## Self-review

- Tasks 1–3 cover confidence, one repair attempt, persistence, one shared boundary, health materialization, and every LLM capture consumer.
- No per-domain threshold, new dependency, or user-editable malformed JSON is introduced.
