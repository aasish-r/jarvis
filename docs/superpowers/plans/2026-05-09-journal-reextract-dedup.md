# Journal Re-Extract Dedup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop journal re-extractions from wiping and recreating existing suggestions. Route newly-extracted items through an LLM judge that compares them against the entry's existing suggestions (pending/approved/dismissed) and creates new, updates-in-place, or skips based on that decision.

**Architecture:** Pure service-layer change to `trigger_extraction` in `backend/app/domains/journal/service.py`. Introduces one new module (`SuggestionJudge`), two Pydantic schemas (`JudgeDecision`, `JudgeResult`), one new prompt (`suggestion_judge_prompt`), one new service helper (`list_by_input_source`). No DB schema changes. Reuses `settings.simple_model` for judge LLM calls. Judge failure falls back to today's dismiss-and-recreate behavior.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy async, Pydantic v2, LiteLLM, pytest. Spec: `docs/superpowers/specs/2026-05-09-journal-reextract-dedup-design.md`.

---

## File Structure

**Create:**
- `backend/app/ai/suggestion_judge.py` — `SuggestionJudge` class; wraps `LiteLLMClient`, handles pre-filter + validate
- `backend/tests/test_suggestion_judge.py` — unit tests for the judge (type filtering, validation, fallback behavior)

**Modify:**
- `backend/app/ai/schemas.py` — add `JudgeDecision` and `JudgeResult`
- `backend/app/ai/prompts.py` — add `suggestion_judge_prompt`
- `backend/app/domains/suggestions/service.py` — add `list_by_input_source`
- `backend/app/domains/journal/service.py` — rewrite the tail of `trigger_extraction`
- `backend/tests/domains/test_journal.py` — rewrite `test_re_extract_dismisses_old_suggestions`; add integration tests for judge flow

Each file has one responsibility:
- `suggestion_judge.py` — decide duplicate relationships between items (orchestration + validation)
- `prompts.py` addition — the judge's prompt string only
- `schemas.py` additions — Pydantic types only
- `list_by_input_source` — a single DB query
- `trigger_extraction` — apply decisions

---

## Task 1: Add `list_by_input_source` helper

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Test: `backend/tests/test_suggestions.py` (create if missing; check first)

- [ ] **Step 1: Check whether a suggestions test file exists**

Run: `ls backend/tests/test_suggestions.py backend/tests/domains/test_suggestions.py 2>/dev/null`

If neither exists, create `backend/tests/test_suggestions.py`. If one exists, use that path. Use whichever path exists/you created for the rest of this task.

- [ ] **Step 2: Write the failing test**

Add to the test file:

```python
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.suggestions.service import (
    create_suggestion,
    dismiss_suggestion,
    list_by_input_source,
)


@pytest.mark.asyncio
async def test_list_by_input_source_returns_all_statuses(db_session: AsyncSession, test_user):
    # One pending, one dismissed, one approved (simulate by setting status directly)
    s_pending = await create_suggestion(
        db_session, test_user.id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Pending task",
            "parsed_data": {},
        },
    )
    s_dismissed = await create_suggestion(
        db_session, test_user.id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Dismissed task",
            "parsed_data": {},
        },
    )
    await dismiss_suggestion(db_session, s_dismissed)

    s_approved = await create_suggestion(
        db_session, test_user.id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "Approved task",
            "parsed_data": {},
        },
    )
    s_approved.status = "approved"
    await db_session.flush()

    # Different input_source — should NOT be returned
    await create_suggestion(
        db_session, test_user.id,
        {
            "input_source_id": "src-2",
            "type": "task",
            "body_text": "Other source",
            "parsed_data": {},
        },
    )

    result = await list_by_input_source(db_session, test_user.id, "src-1")
    ids = {s.id for s in result}
    assert ids == {s_pending.id, s_dismissed.id, s_approved.id}


@pytest.mark.asyncio
async def test_list_by_input_source_user_scoped(db_session: AsyncSession, test_user, second_user):
    await create_suggestion(
        db_session, test_user.id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "User 1",
            "parsed_data": {},
        },
    )
    await create_suggestion(
        db_session, second_user.id,
        {
            "input_source_id": "src-1",
            "type": "task",
            "body_text": "User 2",
            "parsed_data": {},
        },
    )

    result = await list_by_input_source(db_session, test_user.id, "src-1")
    assert len(result) == 1
    assert result[0].body_text == "User 1"
```

If `db_session`, `test_user`, or `second_user` fixtures don't exist with these names, check `backend/tests/conftest.py` for equivalents and substitute. Keep the assertions identical.

- [ ] **Step 3: Run the test — expect failure**

Run: `cd backend && pytest tests/test_suggestions.py::test_list_by_input_source_returns_all_statuses -v`

Expected: `ImportError` for `list_by_input_source`, or `AttributeError`.

- [ ] **Step 4: Implement `list_by_input_source`**

Add to `backend/app/domains/suggestions/service.py`, immediately after `dismiss_by_input_source` (around line 112):

```python
async def list_by_input_source(
    db: AsyncSession, user_id: str, input_source_id: str
) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.input_source_id == input_source_id,
        )
    )
    return list(result.scalars().all())
```

- [ ] **Step 5: Run the tests — expect pass**

Run: `cd backend && pytest tests/test_suggestions.py::test_list_by_input_source_returns_all_statuses tests/test_suggestions.py::test_list_by_input_source_user_scoped -v`

Expected: both PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/tests/test_suggestions.py
git commit -m "feat(suggestions): add list_by_input_source helper

Returns all suggestions (pending, approved, dismissed) for a given
input_source. Scoped by user_id. Used by upcoming journal re-extract
dedup flow."
```

---

## Task 2: Add judge Pydantic schemas

**Files:**
- Modify: `backend/app/ai/schemas.py`

- [ ] **Step 1: Add a failing test**

Add to `backend/tests/test_extraction.py` (bottom of file):

```python
def test_judge_decision_schema_shape():
    from app.ai.schemas import JudgeDecision, JudgeResult

    d = JudgeDecision(new_index=0, match_id=None, merge_preferred=None)
    assert d.new_index == 0
    assert d.match_id is None
    assert d.merge_preferred is None

    d2 = JudgeDecision(new_index=1, match_id="abc", merge_preferred="new")
    assert d2.merge_preferred == "new"

    result = JudgeResult(decisions=[d, d2])
    assert len(result.decisions) == 2
```

- [ ] **Step 2: Run test — expect failure**

Run: `cd backend && pytest tests/test_extraction.py::test_judge_decision_schema_shape -v`

Expected: `ImportError` for `JudgeDecision` / `JudgeResult`.

- [ ] **Step 3: Add the schemas**

Append to `backend/app/ai/schemas.py`:

```python
from typing import Literal


class JudgeDecision(BaseModel):
    new_index: int
    match_id: str | None = None
    merge_preferred: Literal["new", "existing"] | None = None


class JudgeResult(BaseModel):
    decisions: list[JudgeDecision] = []
```

Note: `BaseModel` is already imported at the top of the file. If `Literal` import already exists somewhere, merge — don't duplicate.

- [ ] **Step 4: Run test — expect pass**

Run: `cd backend && pytest tests/test_extraction.py::test_judge_decision_schema_shape -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/schemas.py backend/tests/test_extraction.py
git commit -m "feat(ai): add JudgeDecision and JudgeResult schemas

Pydantic types for the suggestion judge that decides whether newly-
extracted items duplicate existing suggestions."
```

---

## Task 3: Add `suggestion_judge_prompt`

**Files:**
- Modify: `backend/app/ai/prompts.py`

- [ ] **Step 1: Write a failing test**

Append to `backend/tests/test_extraction.py`:

```python
def test_suggestion_judge_prompt_shape():
    from app.ai.prompts import suggestion_judge_prompt

    existing = [
        {
            "id": "a",
            "type": "task",
            "status": "pending",
            "body_text": "Call amma",
            "parsed_data": {"title": "Call amma", "priority": 3},
        }
    ]
    new_items = [
        {
            "index": 0,
            "type": "task",
            "body_text": "Phone amma tonight",
            "parsed_data": {"title": "Phone amma", "priority": 3},
        }
    ]

    system, user = suggestion_judge_prompt(existing, new_items)
    # System prompt mentions the core contract
    assert "duplicate" in system.lower() or "same" in system.lower()
    assert "match_id" in system
    assert "merge_preferred" in system
    assert "new_index" in system
    # User prompt embeds both lists as JSON
    assert "Call amma" in user
    assert "Phone amma tonight" in user
```

- [ ] **Step 2: Run — expect failure**

Run: `cd backend && pytest tests/test_extraction.py::test_suggestion_judge_prompt_shape -v`

Expected: `ImportError`.

- [ ] **Step 3: Add the prompt**

Append to `backend/app/ai/prompts.py`:

```python
def suggestion_judge_prompt(
    existing: list[dict],
    new_items: list[dict],
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "You decide whether newly-extracted items from a journal entry are "
        "duplicates of suggestions that already exist for the same entry.\n\n"
        "Two items are the same if they refer to the same underlying intent "
        "or activity, even if reworded. Only match items of the same `type`. "
        "Never match across types (e.g. do not match a task to a workout).\n\n"
        "For each new item, return a decision:\n"
        "- new_index: the item's index in the new_items list\n"
        "- match_id: the id of an existing item it duplicates, or null if "
        "it is genuinely new\n"
        "- merge_preferred: when match_id is set and the matched item is "
        "pending, set this to 'new' if the new item has more/better "
        "information (richer parsed_data, more specific scheduling, clearer "
        "title), 'existing' if the existing item has more/better info, or "
        "null if they are roughly equivalent. Ignored for approved/dismissed "
        "matches.\n\n"
        "Constraints:\n"
        "- Every new_index MUST appear exactly once in decisions.\n"
        "- match_id MUST be one of the ids in the existing list, or null. "
        "Never invent ids.\n\n"
        'Return JSON: {"decisions": [...]}'
    )
    user = (
        f"existing:\n{json.dumps(existing, indent=2, default=str)}\n\n"
        f"new_items:\n{json.dumps(new_items, indent=2, default=str)}"
    )
    return system, user
```

`json` and `WITNESS_FRAMING` are already imported at the top of the file.

- [ ] **Step 4: Run — expect pass**

Run: `cd backend && pytest tests/test_extraction.py::test_suggestion_judge_prompt_shape -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/prompts.py backend/tests/test_extraction.py
git commit -m "feat(ai): add suggestion_judge_prompt

System prompt instructs the LLM to return per-new-item decisions
(match_id, merge_preferred) with strict constraints on id validity
and decision coverage."
```

---

## Task 4: Create `SuggestionJudge` class

**Files:**
- Create: `backend/app/ai/suggestion_judge.py`
- Create: `backend/tests/test_suggestion_judge.py`

- [ ] **Step 1: Write failing tests**

Create `backend/tests/test_suggestion_judge.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem, JudgeDecision


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


class _FakeSuggestion:
    """Light stand-in for a Suggestion ORM instance."""
    def __init__(self, id: str, type: str, status: str, body_text: str, parsed_data: dict | None = None):
        self.id = id
        self.type = type
        self.status = status
        self.body_text = body_text
        self.parsed_data = parsed_data or {}


@pytest.mark.asyncio
async def test_judge_empty_existing_returns_empty():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={})]
    decisions = await judge.judge(existing=[], new_items=new_items)
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_empty_new_items_returns_empty():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    decisions = await judge.judge(existing=existing, new_items=[])
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_no_shared_types_returns_empty():
    """If no type appears on both sides, judge doesn't call LLM."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "workout", "pending", "Ran 5k")]
    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={})]

    with patch("app.ai.llm.acompletion") as mock:
        decisions = await judge.judge(existing=existing, new_items=new_items)
        assert mock.call_count == 0
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_returns_valid_decision():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma", {"title": "Call amma"})]
    new_items = [
        ExtractedItem(type="task", body_text="Phone amma", parsed_data={"title": "Phone amma"})
    ]

    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "a", "merge_preferred": "existing"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    assert decisions[0] == JudgeDecision(new_index=0, match_id="a", merge_preferred="existing")


@pytest.mark.asyncio
async def test_judge_rejects_hallucinated_match_id():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    new_items = [ExtractedItem(type="task", body_text="Phone amma", parsed_data={})]

    # LLM returns an id that wasn't in existing
    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "zzz-fake", "merge_preferred": "new"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    # Hallucinated match_id coerced to None
    assert decisions[0].match_id is None


@pytest.mark.asyncio
async def test_judge_fills_missing_new_indices():
    """If the LLM drops a decision, judge fills it with match_id=None."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    new_items = [
        ExtractedItem(type="task", body_text="Phone amma", parsed_data={}),
        ExtractedItem(type="task", body_text="Email bhabhi", parsed_data={}),
    ]

    # LLM only returned a decision for index 0
    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "a", "merge_preferred": "existing"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 2
    indices = {d.new_index for d in decisions}
    assert indices == {0, 1}
    by_idx = {d.new_index: d for d in decisions}
    assert by_idx[0].match_id == "a"
    assert by_idx[1].match_id is None  # filled as "no match"


@pytest.mark.asyncio
async def test_judge_deduplicates_repeated_new_indices():
    """If the LLM duplicates a new_index, only the first is kept."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [
        _FakeSuggestion("a", "task", "pending", "Call amma"),
        _FakeSuggestion("b", "task", "pending", "Email bhabhi"),
    ]
    new_items = [ExtractedItem(type="task", body_text="Phone amma", parsed_data={})]

    response = json.dumps(
        {
            "decisions": [
                {"new_index": 0, "match_id": "a", "merge_preferred": "existing"},
                {"new_index": 0, "match_id": "b", "merge_preferred": "new"},
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    assert decisions[0].match_id == "a"  # first one kept
```

- [ ] **Step 2: Run tests — expect failure**

Run: `cd backend && pytest tests/test_suggestion_judge.py -v`

Expected: All fail with `ModuleNotFoundError: No module named 'app.ai.suggestion_judge'`.

- [ ] **Step 3: Implement `SuggestionJudge`**

Create `backend/app/ai/suggestion_judge.py`:

```python
import logging

from app.ai.llm import LiteLLMClient
from app.ai.prompts import suggestion_judge_prompt
from app.ai.schemas import ExtractedItem, JudgeDecision, JudgeResult

logger = logging.getLogger(__name__)


class SuggestionJudge:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def judge(
        self,
        existing: list,  # list[Suggestion] — typed as list to avoid circular import
        new_items: list[ExtractedItem],
    ) -> list[JudgeDecision]:
        if not existing or not new_items:
            return []

        existing_types = {s.type for s in existing}
        new_types = {item.type for item in new_items}
        shared_types = existing_types & new_types
        if not shared_types:
            logger.info(
                "Judge skipped: no shared types (existing=%s new=%s)",
                existing_types, new_types,
            )
            return []

        # Only send items whose type appears on both sides to keep the prompt small.
        existing_payload = [
            {
                "id": s.id,
                "type": s.type,
                "status": s.status,
                "body_text": s.body_text,
                "parsed_data": s.parsed_data,
            }
            for s in existing
            if s.type in shared_types
        ]
        new_payload = [
            {
                "index": i,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
            }
            for i, item in enumerate(new_items)
            if item.type in shared_types
        ]

        if not existing_payload or not new_payload:
            return []

        system, user = suggestion_judge_prompt(existing_payload, new_payload)
        logger.info(
            "Judge calling LLM existing=%d new=%d shared_types=%s",
            len(existing_payload), len(new_payload), shared_types,
        )
        raw = await self.llm.complete(user, response_model=JudgeResult, system_prompt=system)

        return self._validate(raw.decisions, existing, new_items, shared_types)

    @staticmethod
    def _validate(
        raw_decisions: list[JudgeDecision],
        existing: list,
        new_items: list[ExtractedItem],
        shared_types: set[str],
    ) -> list[JudgeDecision]:
        existing_ids = {s.id for s in existing}
        seen_indices: set[int] = set()
        cleaned: list[JudgeDecision] = []

        # Build set of indices that were sent to the LLM (items of shared types)
        eligible_indices = {
            i for i, item in enumerate(new_items) if item.type in shared_types
        }

        for d in raw_decisions:
            if d.new_index in seen_indices:
                continue  # drop duplicate
            if d.new_index not in eligible_indices:
                continue  # LLM returned an index we didn't ask about
            seen_indices.add(d.new_index)
            match_id = d.match_id if d.match_id in existing_ids else None
            cleaned.append(
                JudgeDecision(
                    new_index=d.new_index,
                    match_id=match_id,
                    merge_preferred=d.merge_preferred if match_id else None,
                )
            )

        # Fill in missing eligible indices with no-match decisions
        missing = eligible_indices - seen_indices
        for i in sorted(missing):
            cleaned.append(JudgeDecision(new_index=i, match_id=None, merge_preferred=None))

        # Non-eligible indices (items whose type didn't appear on both sides)
        # are NOT added here — the caller treats their absence as "no match".
        # But for the contract guarantee that every new_index has a decision
        # if we returned any decisions, we also add no-match for them.
        for i, item in enumerate(new_items):
            if i in eligible_indices:
                continue
            if any(c.new_index == i for c in cleaned):
                continue
            cleaned.append(JudgeDecision(new_index=i, match_id=None, merge_preferred=None))

        return sorted(cleaned, key=lambda c: c.new_index)
```

- [ ] **Step 4: Run tests — expect pass**

Run: `cd backend && pytest tests/test_suggestion_judge.py -v`

Expected: all 6 tests PASS.

If `test_judge_no_shared_types_returns_empty` still returns an empty list but the judge added filler decisions, re-read the test — it asserts `decisions == []`. The implementation returns `[]` before calling `_validate` when `shared_types` is empty, so this passes. If it doesn't, the early-return branch is missing.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/suggestion_judge.py backend/tests/test_suggestion_judge.py
git commit -m "feat(ai): add SuggestionJudge for dedup decisions

Wraps LiteLLMClient to compare newly-extracted items against existing
suggestions for the same journal entry. Pre-filters to shared types,
validates LLM output against known ids, fills missing decisions with
no-match defaults."
```

---

## Task 5: Wire judge into `trigger_extraction`

This is the load-bearing task. The service now:
1. Loads all existing suggestions for the entry (pending + approved + dismissed)
2. Calls the judge
3. Applies decisions: create new, update pending in place, skip approved/dismissed matches
4. Falls back to dismiss-and-recreate on judge failure
5. Logs counters via `log_llm_call`

**Files:**
- Modify: `backend/app/domains/journal/service.py`
- Test: `backend/tests/domains/test_journal.py`

- [ ] **Step 1: Write failing integration tests (one per branch)**

Append to `backend/tests/domains/test_journal.py`:

```python
async def test_re_extract_no_existing_creates_all_new(client, auth_headers):
    """First extract: no existing suggestions, all items become new."""
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_json = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma", "priority": 3}, "goal_id": None},
        ]
    })

    call_count = 0
    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)
    assert res.status_code == 200

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1


async def test_re_extract_skips_duplicate_of_pending(client, auth_headers):
    """Second extract: new item duplicates existing pending; no new suggestion."""
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_json = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma", "priority": 3}, "goal_id": None},
        ]
    })

    # First extract: triage + extract → 1 suggestion
    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    suggestions_after_first = await client.get("/api/suggestions", headers=auth_headers)
    first_id = suggestions_after_first.json()[0]["id"]

    # Second extract: triage + extract + judge, judge says "match, prefer existing"
    judge_json = json.dumps({
        "decisions": [{"new_index": 0, "match_id": first_id, "merge_preferred": "existing"}]
    })

    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    suggestions_after_second = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions_after_second.json()) == 1
    assert suggestions_after_second.json()[0]["id"] == first_id


async def test_re_extract_updates_pending_in_place_when_new_preferred(client, auth_headers):
    """Judge says 'new' has better info → existing pending is updated in place."""
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Run tomorrow."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_v1 = json.dumps({
        "items": [
            {"type": "task", "body_text": "Go for a run",
             "parsed_data": {"title": "Run", "priority": 3}, "goal_id": None},
        ]
    })
    extract_v2 = json.dumps({
        "items": [
            {"type": "task", "body_text": "Go for a 30-min run tomorrow at 7am",
             "parsed_data": {
                 "title": "Morning run", "priority": 2,
                 "scheduled_time": "07:00", "estimated_minutes": 30,
             }, "goal_id": None},
        ]
    })

    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_v1)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    before = await client.get("/api/suggestions", headers=auth_headers)
    pending_id = before.json()[0]["id"]

    judge_json = json.dumps({
        "decisions": [{"new_index": 0, "match_id": pending_id, "merge_preferred": "new"}]
    })

    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_v2)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    after = await client.get("/api/suggestions", headers=auth_headers)
    assert len(after.json()) == 1
    assert after.json()[0]["id"] == pending_id  # same row, not a new one
    assert after.json()[0]["body_text"] == "Go for a 30-min run tomorrow at 7am"
    assert after.json()[0]["parsed_data"]["priority"] == 2


async def test_re_extract_does_not_resurrect_dismissed(client, auth_headers):
    """Judge matches new item to a dismissed suggestion → skip, no resurrection."""
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_json = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma"}, "goal_id": None},
        ]
    })

    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    before = await client.get("/api/suggestions", headers=auth_headers)
    sugg_id = before.json()[0]["id"]

    # Dismiss it
    await client.post(
        f"/api/suggestions/{sugg_id}/dismiss",
        headers=auth_headers,
    )

    # Confirm dismissed (pending list now empty)
    pending_after_dismiss = await client.get("/api/suggestions", headers=auth_headers)
    assert len(pending_after_dismiss.json()) == 0

    # Re-extract with judge returning a match to the dismissed suggestion
    judge_json = json.dumps({
        "decisions": [{"new_index": 0, "match_id": sugg_id, "merge_preferred": "new"}]
    })
    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    pending_final = await client.get("/api/suggestions", headers=auth_headers)
    assert len(pending_final.json()) == 0  # still dismissed, not resurrected


async def test_re_extract_genuinely_new_item_creates_suggestion(client, auth_headers):
    """Two items: one dupes existing, one is genuinely new."""
    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_v1 = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma"}, "goal_id": None},
        ]
    })
    extract_v2 = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma"}, "goal_id": None},
            {"type": "task", "body_text": "Email bhabhi",
             "parsed_data": {"title": "Email bhabhi"}, "goal_id": None},
        ]
    })

    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_v1)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    before = await client.get("/api/suggestions", headers=auth_headers)
    amma_id = before.json()[0]["id"]

    judge_json = json.dumps({
        "decisions": [
            {"new_index": 0, "match_id": amma_id, "merge_preferred": "existing"},
            {"new_index": 1, "match_id": None, "merge_preferred": None},
        ]
    })
    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_v2)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    after = await client.get("/api/suggestions", headers=auth_headers)
    assert len(after.json()) == 2
    bodies = {s["body_text"] for s in after.json()}
    assert bodies == {"Call amma", "Email bhabhi"}
```

If the `/api/suggestions/{id}/dismiss` route or the response format differs in your codebase, adjust the test to use the actual dismiss flow — grep the suggestions router to confirm. The assertions themselves (the "still 0 pending" and "2 pending" counts) are what matter; the route URL is just a way to produce the state.

- [ ] **Step 2: Run the new tests — expect failure**

Run: `cd backend && pytest tests/domains/test_journal.py -k "re_extract" -v`

Expected: All new tests fail — likely because the judge isn't called yet, so the old dismiss-and-recreate flow either creates too few or too many suggestions.

- [ ] **Step 3: Rewrite the tail of `trigger_extraction`**

Open `backend/app/domains/journal/service.py`. Replace the entire block from line 109 to line 124 (the `# Dismiss old pending suggestions...` comment through the final `for item in result.items: ... create_suggestion(...)` loop) with:

```python
    # Dedup against existing suggestions for this entry
    from app.ai.schemas import JudgeDecision
    from app.ai.suggestion_judge import SuggestionJudge
    from app.domains.suggestions.service import list_by_input_source, update_suggestion

    existing = await list_by_input_source(db, user_id, entry.id)

    if result.items and existing:
        judge_llm = LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)
        judge = SuggestionJudge(judge_llm)
        try:
            decisions = await judge.judge(existing, result.items)
        except Exception:
            logger.warning(
                "Judge failed entry=%s user=%s; falling back to dismiss-and-recreate",
                entry.id, user_id,
            )
            await dismiss_by_input_source(db, user_id, entry.id)
            decisions = [
                JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
                for i in range(len(result.items))
            ]
    else:
        decisions = [
            JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
            for i in range(len(result.items))
        ]

    decisions_by_index = {d.new_index: d for d in decisions}
    counters = {
        "new_created": 0,
        "updated_in_place": 0,
        "skipped_pending": 0,
        "skipped_approved": 0,
        "skipped_dismissed": 0,
    }

    for i, item in enumerate(result.items):
        decision = decisions_by_index.get(i) or JudgeDecision(
            new_index=i, match_id=None, merge_preferred=None
        )
        match = next((s for s in existing if s.id == decision.match_id), None)

        if match is None:
            await create_suggestion(
                db, user_id,
                {
                    "input_source_id": entry.id,
                    "type": item.type,
                    "body_text": item.body_text,
                    "parsed_data": item.parsed_data,
                    "goal_id": item.goal_id,
                },
            )
            counters["new_created"] += 1
            continue

        if match.status == "approved":
            counters["skipped_approved"] += 1
            continue
        if match.status == "dismissed":
            counters["skipped_dismissed"] += 1
            continue

        # match is pending
        if decision.merge_preferred == "new":
            await update_suggestion(
                db, match,
                {
                    "body_text": item.body_text,
                    "parsed_data": item.parsed_data,
                    "goal_id": item.goal_id,
                },
            )
            counters["updated_in_place"] += 1
        else:
            counters["skipped_pending"] += 1

    logger.info(
        "Extraction complete entry=%s user=%s created=%d updated=%d "
        "skipped_pending=%d skipped_approved=%d skipped_dismissed=%d",
        entry.id, user_id,
        counters["new_created"], counters["updated_in_place"],
        counters["skipped_pending"], counters["skipped_approved"],
        counters["skipped_dismissed"],
    )
```

Then, further down in the function, find the existing line:

```python
    entry.extraction_status = "extracted"
    await db.flush()
    logger.info(
        "Extraction complete entry=%s items=%d user=%s", entry.id, len(result.items), user_id
    )
```

Remove the old `logger.info("Extraction complete ...")` call (the new counters log above replaces it), but keep `entry.extraction_status = "extracted"` and `await db.flush()`.

Finally, change the return value at the bottom of `trigger_extraction` from:

```python
    return len(result.items)
```

to:

```python
    return counters["new_created"] + counters["updated_in_place"]
```

This keeps the existing API contract (`ExtractResponse.suggestion_count`) meaningful: it now counts items the user will see as new or changed in the rail, not items re-dismissed and re-created.

- [ ] **Step 4: Run the new integration tests — expect pass**

Run: `cd backend && pytest tests/domains/test_journal.py -k "re_extract" -v`

Expected: all 5 new `re_extract_*` tests PASS.

If `test_re_extract_updates_pending_in_place_when_new_preferred` fails on the assertion that `body_text` changed, check that `update_suggestion` is being called — its implementation in `backend/app/domains/suggestions/service.py:55` iterates `data.items()` and `setattr`s each key, which should update body_text/parsed_data/goal_id correctly.

- [ ] **Step 5: Run the full test file to catch regressions**

Run: `cd backend && pytest tests/domains/test_journal.py -v`

Expected: all tests pass EXCEPT `test_re_extract_dismisses_old_suggestions` — that one encodes old behavior and will be updated in Task 6. If any *other* test fails, investigate and fix before moving on.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/journal/service.py backend/tests/domains/test_journal.py
git commit -m "feat(journal): dedup suggestions on re-extract via LLM judge

Replaces the destructive dismiss-and-recreate flow in trigger_extraction
with a judge-driven dedup:
  - no match  -> create new suggestion
  - pending match w/ merge_preferred='new' -> update in place
  - pending match otherwise -> skip (existing preserved)
  - approved match -> skip (don't resurrect or mutate)
  - dismissed match -> skip (respect dismissal)

Judge failures fall back to the previous dismiss-and-recreate behavior.
Extraction counters are logged per call. ExtractResponse.suggestion_count
now reports new_created + updated_in_place rather than total extracted
items, so it reflects what the user will see as changed in the rail.

Spec: docs/superpowers/specs/2026-05-09-journal-reextract-dedup-design.md"
```

---

## Task 6: Update the existing re-extract test

The test `test_re_extract_dismisses_old_suggestions` at `backend/tests/domains/test_journal.py:172` encodes the old behavior (second extract dismisses old suggestion and creates a new one — net count stays at 1). Under the new behavior, the second extract skips because the judge matches the new item to the existing pending one — net count also stays at 1, but the semantics and call chain differ.

**Files:**
- Modify: `backend/tests/domains/test_journal.py`

- [ ] **Step 1: Read the current test**

Read `backend/tests/domains/test_journal.py:172-220` to ensure you're replacing the right lines.

- [ ] **Step 2: Rewrite the test to reflect new semantics**

Replace the entire `test_re_extract_dismisses_old_suggestions` function with:

```python
async def test_re_extract_preserves_existing_pending_via_judge(client, auth_headers):
    """Re-extract does not duplicate pending suggestions; judge skips exact matches."""
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    triage_true = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_one = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"priority": 3, "title": "Call amma"},
             "goal_id": None},
        ]
    })

    # First extract: triage + extract → 1 pending suggestion
    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_true)
        return _mock_llm_response(extract_one)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 1
    original_id = suggestions.json()[0]["id"]

    # Second extract: triage + extract + judge (match, prefer existing) → still 1
    judge_json = json.dumps({
        "decisions": [
            {"new_index": 0, "match_id": original_id, "merge_preferred": "existing"}
        ]
    })
    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_true)
        if call_count == 2:
            return _mock_llm_response(extract_one)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    final = await client.get("/api/suggestions", headers=auth_headers)
    assert len(final.json()) == 1
    assert final.json()[0]["id"] == original_id  # same row, not a new one
```

- [ ] **Step 3: Run it**

Run: `cd backend && pytest tests/domains/test_journal.py::test_re_extract_preserves_existing_pending_via_judge -v`

Expected: PASS.

- [ ] **Step 4: Run the whole journal test file to confirm no regressions**

Run: `cd backend && pytest tests/domains/test_journal.py -v`

Expected: ALL tests pass.

- [ ] **Step 5: Run the whole backend test suite**

Run: `cd backend && pytest -x`

Expected: all tests pass. The `-x` stops on first failure so you can investigate immediately if something regressed.

- [ ] **Step 6: Commit**

```bash
git add backend/tests/domains/test_journal.py
git commit -m "test(journal): update re-extract test for judge-based dedup

Old test asserted dismiss-and-recreate semantics; new behavior
preserves the existing pending suggestion when the judge matches
a new item to it."
```

---

## Task 7: Add audit log entry for the judge call

The spec calls for a `log_llm_call` entry with `action_type="judge"` containing the counter breakdown. This is additive — it doesn't change behavior, just gives us an audit trail for debugging specific entries.

**Files:**
- Modify: `backend/app/domains/journal/service.py`

- [ ] **Step 1: Write a failing test**

Append to `backend/tests/domains/test_journal.py`:

```python
async def test_re_extract_logs_judge_audit_entry(client, auth_headers, db_session):
    """A judge call should produce an AiAuditLog with action_type='judge'."""
    from sqlalchemy import select
    from app.domains.audit.models import AiAuditLog

    await client.put(
        "/api/journal/2026-05-08",
        headers=auth_headers,
        json={"text": "Call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_json = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma",
             "parsed_data": {"title": "Call amma"}, "goal_id": None},
        ]
    })

    # First extract creates 1 suggestion
    call_count = 0
    async def first_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=first_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    before = await client.get("/api/suggestions", headers=auth_headers)
    pending_id = before.json()[0]["id"]

    judge_json = json.dumps({
        "decisions": [{"new_index": 0, "match_id": pending_id, "merge_preferred": "existing"}]
    })
    call_count = 0
    async def second_pass(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(judge_json)

    with patch("app.ai.llm.acompletion", side_effect=second_pass):
        await client.post("/api/journal/2026-05-08/extract", headers=auth_headers)

    result = await db_session.execute(
        select(AiAuditLog).where(AiAuditLog.action_type == "judge")
    )
    judge_logs = list(result.scalars().all())
    assert len(judge_logs) == 1
    output = judge_logs[0].output_data
    assert output["skipped_pending"] == 1
    assert output["new_created"] == 0
```

If the `db_session` fixture isn't available at the integration layer in `test_journal.py`, check `conftest.py` for what's in scope. Use whichever async session fixture the existing integration tests can reach. If none, construct a fresh async session inline — the point is to query `AiAuditLog`.

- [ ] **Step 2: Run — expect failure**

Run: `cd backend && pytest tests/domains/test_journal.py::test_re_extract_logs_judge_audit_entry -v`

Expected: `assert len(judge_logs) == 1` fails (no audit entry yet; result length is 0).

- [ ] **Step 3: Add the audit log call**

In `backend/app/domains/journal/service.py`, immediately before the `entry.extraction_status = "extracted"` line (right after the `logger.info("Extraction complete ...")` counters log you added in Task 5), add:

```python
    # Only log a judge audit entry when we actually called the judge
    if existing and result.items:
        await log_llm_call(
            db, user_id,
            "judge",
            f"{len(existing)} existing, {len(result.items)} new",
            counters,
            settings.simple_model,
            source_id=entry.id,
        )
```

`log_llm_call` is already imported at the top of the file (line 7).

- [ ] **Step 4: Run — expect pass**

Run: `cd backend && pytest tests/domains/test_journal.py::test_re_extract_logs_judge_audit_entry -v`

Expected: PASS.

- [ ] **Step 5: Run the whole suite one more time**

Run: `cd backend && pytest -x`

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/journal/service.py backend/tests/domains/test_journal.py
git commit -m "feat(journal): log judge audit entry per extraction

Adds an AiAuditLog row with action_type='judge' whenever the judge
is actually invoked (existing suggestions present AND new items to
consider). Output stores the counter breakdown:
new_created, updated_in_place, skipped_pending, skipped_approved,
skipped_dismissed."
```

---

## Task 8: Manual verification

**No code changes.** This is the end-to-end sanity check before merging.

- [ ] **Step 1: Start the stack**

Run: `make dev`

Wait until backend listens on `:8000` and frontend on `:5173`.

- [ ] **Step 2: Verify the 5 scenarios from the spec**

Using the frontend UI (log in, pick any journal date):

1. **Fresh entry:** Write "Going for a run tomorrow at 7am. Need to call amma." → Extract → confirm 2 suggestions appear in the rail.
2. **Append new content:** Edit the same entry, append "Also buying groceries this evening." → Save → Extract → confirm only the new grocery suggestion appears; the run and call-amma suggestions stay unchanged (same ids).
3. **Enrich existing content:** Edit the entry, change "call amma" to "call amma at 8pm, urgent" → Save → Extract → confirm no duplicate; the existing amma suggestion's `body_text` or `parsed_data` shows the new priority/time (open it in the rail to inspect).
4. **Approve then re-extract:** Approve the run suggestion (it becomes a real Task) → Save journal (no change) → Extract → confirm no new "run" suggestion appears.
5. **Dismiss then re-extract:** Dismiss the groceries suggestion → Save journal (still mentions groceries) → Extract → confirm no new "groceries" suggestion appears.

- [ ] **Step 3: Check the logs**

Run: `grep "Extraction complete" backend/*.log 2>/dev/null | tail -5`

(Or however the backend is writing structured logs — check `make logs` output.) Confirm you see `created=`, `updated=`, `skipped_*=` counters. A re-extract after an edit that added one genuinely new item should show `created=1`, and a re-extract with no changes should show `skipped_pending=N` with `created=0`.

- [ ] **Step 4: Check the audit log**

From a SQL shell:

```sql
SELECT action_type, output_data, created_at
FROM ai_audit_logs
WHERE action_type = 'judge'
ORDER BY created_at DESC
LIMIT 5;
```

Confirm the counters match what the structured log said.

- [ ] **Step 5: Note any divergences**

If the UI shows something the tests didn't predict — stale suggestion body text, the wrong counter moving, the rail flashing new items that should be duplicates — capture which scenario and commit a fix before merging.

---

## Self-Review Checklist

After implementation:

- [ ] Every spec section has an implementing task (data model → no-op, architecture → tasks 1–5, behavior → task 5, edge cases → task 4 + task 5, observability → task 7, testing → covered across 4/5/6/7, rollout → task 8)
- [ ] No placeholders or TODOs in the plan
- [ ] Method signatures match across tasks: `judge(existing, new_items)`, `list_by_input_source(db, user_id, input_source_id)`, `suggestion_judge_prompt(existing, new_items)`
- [ ] `JudgeDecision` fields (`new_index`, `match_id`, `merge_preferred`) used consistently
- [ ] Every task ends with a commit
