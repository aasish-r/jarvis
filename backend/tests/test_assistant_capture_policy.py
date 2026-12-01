"""Capture policy v3: candidate items are notes, commitments are tasks (ADR-0053).

The framework: a Note List holds **Notes** (candidate items the user is
considering), a **Comment** annotates a note, and only **commitments** are
tasks. It replaces ADR-0052's "ideas become tasks" policy for capture semantics:
the 2026-10-29 career conversation proved the prose could not live without a
capture model, but "every idea is a task" over-corrected — an option the user is
merely weighing is an item to revisit, not a commitment to do.

These assertions pin the policy strings themselves. The prompt-coherence test
separately guarantees that every tool name the prose uses is offered on step
one, which is why the comment tool is described but never named here (it is
discoverable, not core).
"""

from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT
from app.ai.capabilities import build_default_registry


def _description(capability_name: str) -> str:
    capability = build_default_registry().get(capability_name)
    assert capability is not None, f"{capability_name} is missing from the registry"
    return capability.description


def test_prompt_captures_each_candidate_as_its_own_note_unprompted():
    assert "without waiting to be asked" in ASSISTANT_SYSTEM_PROMPT
    assert "is its own note" in ASSISTANT_SYSTEM_PROMPT
    assert "one notes__add call per item" in ASSISTANT_SYSTEM_PROMPT
    assert "never one prose note that lists them" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_searches_and_reuses_a_list_then_says_what_was_saved():
    assert "notes__search" in ASSISTANT_SYSTEM_PROMPT
    assert "reuse one" in ASSISTANT_SYSTEM_PROMPT
    assert "creating a list only when none fits" in ASSISTANT_SYSTEM_PROMPT
    assert "say what you saved" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_weighing_candidates_makes_one_decision_task_not_one_per_candidate():
    assert "one decision task with tasks__create" in ASSISTANT_SYSTEM_PROMPT
    assert "undated, linked to the goal it serves" in ASSISTANT_SYSTEM_PROMPT
    assert "never one task per candidate" in ASSISTANT_SYSTEM_PROMPT
    assert "Only commitments" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_annotates_a_named_item_without_naming_the_comment_tool():
    # The comment tool is visible but non-core, so model-facing prose that named
    # it would promise a step-one call the turn does not offer (ADR-0043).
    assert "comment on that note" in ASSISTANT_SYSTEM_PROMPT
    assert "things to try" in ASSISTANT_SYSTEM_PROMPT
    assert "notes__comment" not in ASSISTANT_SYSTEM_PROMPT
    assert "notes__comments" not in ASSISTANT_SYSTEM_PROMPT


def test_prompt_states_are_tags_in_the_users_own_vocabulary():
    assert "a tag in the user's own wording" in ASSISTANT_SYSTEM_PROMPT
    assert "'explored', 'dropped', 'considering'" in ASSISTANT_SYSTEM_PROMPT
    assert "never invent a reserved namespace" in ASSISTANT_SYSTEM_PROMPT
    # Dropping an item is a state, not a deletion.
    assert "never delete a note to mark it dropped" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_saves_lessons_as_memories_not_notes():
    assert "A note is not a lesson" in ASSISTANT_SYSTEM_PROMPT
    assert "save a lesson with memory__remember" in ASSISTANT_SYSTEM_PROMPT
    assert "learnings__create" not in ASSISTANT_SYSTEM_PROMPT


def test_prompt_is_no_longer_the_ideas_are_tasks_policy():
    # ADR-0052's absolutes: a candidate is never a task, and a note is never a
    # home for something to consider.
    assert "capture each distinct item as its own task" not in ASSISTANT_SYSTEM_PROMPT
    assert "Never put a list of actions, ideas, or options into a note" not in (
        ASSISTANT_SYSTEM_PROMPT
    )
    assert "a goal for each outcome and a task for each action" not in ASSISTANT_SYSTEM_PROMPT


def test_notes_add_description_saves_one_note_item_not_a_plan():
    description = _description("notes.add")
    assert "Save one note" in description
    assert "candidate item the user is considering, or reference material" in description
    assert "one call per item" in description
    assert "never one note that lists several" in description
    assert "never a plan or a list of ideas" not in description


def test_tasks_create_description_keeps_tasks_for_commitments_only():
    description = _description("tasks.create")
    assert "a commitment the user has decided to do" in description
    assert "When the user lists several commitments, create one task per item" in description
    assert "a discussion weighing them is one decision task" in description
    assert "never create a task per candidate" in description
