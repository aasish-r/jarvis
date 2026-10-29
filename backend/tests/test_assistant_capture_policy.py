"""Capture policy: things to do become tasks, reference material is a note.

The failure this pins: a production career-planning conversation (Oct 2026) was
answered with one prose Note listing the user's buckets and ideas. The note was
not trackable — it could not be scheduled, completed, or moved — and the user
expected one item per idea instead ("Create content", "Grow medicinal plants").
A Note is reference material; the model must translate a "make notes to track
this" ask into the objects that actually track it: tasks (and goals for
outcomes). ADR-0052 records the decision.

The prompt-coherence test separately guarantees every tool these strings name is
offered on step one; here we pin the policy itself.
"""

from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT
from app.ai.capabilities import build_default_registry


def _description(capability_name: str) -> str:
    capability = build_default_registry().get(capability_name)
    assert capability is not None, f"{capability_name} is missing from the registry"
    return capability.description


def test_prompt_captures_each_item_as_its_own_task():
    assert "one call per item" in ASSISTANT_SYSTEM_PROMPT
    assert "tasks__create" in ASSISTANT_SYSTEM_PROMPT
    assert "Leave undecided items unscheduled" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_forbids_a_plan_inside_a_note():
    assert "Never put a list of actions, ideas, or options into a note" in ASSISTANT_SYSTEM_PROMPT
    assert "not a place to track things to do" in ASSISTANT_SYSTEM_PROMPT


def test_prompt_translates_a_notes_ask_into_trackable_objects():
    # The user's words said "notes", the right objects are goals + tasks.
    assert "make 'notes'" in ASSISTANT_SYSTEM_PROMPT
    assert "a goal for each outcome and a task for each action" in ASSISTANT_SYSTEM_PROMPT


def test_notes_add_description_sends_plans_and_idea_lists_to_tasks():
    description = _description("notes.add")
    assert "never a plan or a list of ideas" in description
    assert "capture each idea as its own task" in description


def test_tasks_create_description_takes_one_item_per_call():
    description = _description("tasks.create")
    assert "create one task per item" in description
    assert "When the user lists several things to track, create one task per item" in description
