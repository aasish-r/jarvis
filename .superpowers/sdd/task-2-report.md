# Task 2 Report: Suggestion Materialization And Journal Learning Context

## Scope completed

Implemented Task 2 inside the requested worktree and limited code changes to:

- `backend/app/domains/suggestions/service.py`
- `backend/app/ai/prompts.py`
- `backend/app/ai/extraction.py`
- `backend/app/ai/extractors/generic.py`
- `backend/tests/domains/test_learnings.py`
- `backend/tests/test_extraction.py`

No frontend files or later-task files were touched. I also did not modify the learning domain service, even though the brief’s sample code referenced helper functions there; the equivalent behavior was implemented inside the owned Task 2 files to stay within scope.

## TDD flow followed

### 1. Added failing tests first

Added:

- `test_approve_learning_suggestion_creates_learning`
- `test_approve_learning_evidence_suggestion_creates_evidence`
- `test_extraction_prompt_includes_active_learnings_context`

### 2. Verified the red state

Observed expected failures before implementation:

- suggestion approval failed with `Unknown suggestion type: learning`
- suggestion approval failed with `Unknown suggestion type: learning_evidence`
- prompt test failed with `TypeError: extraction_prompt() got an unexpected keyword argument 'active_learnings'`

Note: the brief said to run `venv/bin/pytest` from the worktree backend, but this worktree does not contain its own `venv/`. I used the existing repo backend virtualenv at `/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest`.

## Implementation

### Suggestion materialization

In `backend/app/domains/suggestions/service.py`:

- added `learning` materialization using the existing learning creation flow
- added `learning_evidence` materialization using the existing evidence creation flow
- used `input_source.date` as fallback `occurred_on` when missing
- validated that `learning_id` belongs to the approving user before creating evidence
- registered both new suggestion types in `MATERIALIZE_MAP`

### Prompt and extraction context

In `backend/app/ai/prompts.py`:

- extended `extraction_prompt(...)` to accept `active_learnings`
- added `learning` and `learning_evidence` to the allowed extraction item types
- added the exact learning schema guidance from the brief
- appended an active learnings context block with the required polarity guidance:
  `followed | drifted | noticed`

In `backend/app/ai/extraction.py`:

- added active-learning context loading for journal reflection runs
- loaded active learnings plus up to 3 recent evidence items per learning
- passed that context into the generic extraction path
- extended `extract_from_triage(...)` so tests and legacy callers can pass the same context

In `backend/app/ai/extractors/generic.py`:

- accepted `active_learnings`
- passed it through to `extraction_prompt(...)`

## Verification

Fresh verification commands run after implementation:

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/domains/test_learnings.py -k "suggestion" -q
```

Result:

- `2 passed, 8 deselected`

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/test_extraction.py::test_extraction_prompt_includes_active_learnings_context tests/domains/test_learnings.py -q
```

Result:

- `11 passed`

```bash
/Users/arampalli/code/misc/jarvis/backend/venv/bin/pytest tests/test_extraction.py -q
```

Result:

- `15 passed`

## Commit

Committed after verification with:

```bash
git commit -m "feat: extract journal learnings through suggestions"
```

---

## Review fix: prompt scoping and archived learning context

Applied the Task 2 review fix in the same worktree with a minimal scoped diff:

- gated the learning-specific prompt block in `backend/app/ai/prompts.py` behind `triaged_domains.get("has_journal_reflection")`
- gated the allowed extraction item types so non-journal generic extraction no longer advertises `learning` or `learning_evidence`
- kept the journal-reflection path unchanged when `has_journal_reflection` is true
- added `test_non_journal_extraction_prompt_omits_learning_guidance`
- added `test_active_learnings_context_excludes_archived_items`

Red/green verification:

```bash
backend/.venv/bin/pytest backend/tests/test_extraction.py::test_non_journal_extraction_prompt_omits_learning_guidance backend/tests/domains/test_learnings.py::test_active_learnings_context_excludes_archived_items
```

Red result before the fix:

- `test_non_journal_extraction_prompt_omits_learning_guidance` failed because the prompt still contained `Active learnings from prior journal reflection`
- `test_active_learnings_context_excludes_archived_items` already passed, confirming archived filtering existed in the extraction context loader

Covering focused verification after the fix:

```bash
backend/.venv/bin/pytest backend/tests/test_extraction.py backend/tests/domains/test_learnings.py
```

Output summary:

- `27 passed in 3.19s`
