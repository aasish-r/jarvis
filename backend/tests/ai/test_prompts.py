"""Coverage for SPEC-3: meal portion grammar in extraction_prompt."""

from datetime import date

from app.ai.prompts import extraction_prompt, suggestion_judge_prompt
from app.ai.task_parser import TASK_PARSE_INSTRUCTION


def _meal_prompt() -> str:
    sys, _ = extraction_prompt(
        "test journal",
        {"has_nutrition": True},
        [],
        today=date(2026, 5, 20),
    )
    return sys


def test_extraction_prompt_documents_explicit_grams_portion():
    s = _meal_prompt()
    assert "Portion phrases" in s
    assert "consumed_g" in s
    # Cardinal example must be in the prompt verbatim
    assert "made salad with 200g paneer" in s


def test_extraction_prompt_documents_named_fraction_portion():
    s = _meal_prompt()
    assert "half of" in s.lower()
    # Fractional cue field is named so enrichment can read it
    assert "consumed_fraction" in s


def test_extraction_prompt_documents_two_number_form():
    s = _meal_prompt()
    assert "ate Yg from a Zg" in s


def test_extraction_prompt_forbids_llm_setting_prepared_total_g():
    s = _meal_prompt()
    assert "prepared_total_g is NEVER populated by you" in s


def test_extraction_prompt_treats_preparation_qualifiers_as_modifiers():
    s = _meal_prompt()
    assert "Preparation qualifiers" in s
    assert "less oil" in s
    # The qualifier must not become its own ingredient.
    assert "do NOT add oil as an ingredient" in s


def test_extraction_prompt_preserves_existing_meal_rules():
    # Regression: the new portion block must not have removed earlier rules.
    s = _meal_prompt()
    assert "Never fabricate" in s
    assert "food_hint" in s
    assert "kcal_user_declared" in s
    assert "grams_per_unit" in s


def test_extraction_prompt_mentions_task_life_area():
    s = _meal_prompt()
    assert "life_area" in s
    assert "work" in s
    assert "personal" in s


def test_extraction_prompt_without_targets_is_unchanged():
    system, user = extraction_prompt(
        "journal text", {"has_tasks": True}, [], today=date(2026, 5, 20)
    )
    assert user == "Journal entry:\n---\njournal text\n---"
    assert "TARGET SEGMENTS" not in user
    assert "DELTA EXTRACTION" not in system


def test_extraction_prompt_with_targets_separates_context_from_targets():
    system, user = extraction_prompt(
        "Full entry text",
        {"has_tasks": True},
        [],
        today=date(2026, 5, 20),
        targets=["new segment", "changed line"],
    )
    assert "FULL ENTRY (context only — do NOT extract from this):\nFull entry text" in user
    assert "TARGET SEGMENTS — extract ONLY from these (verbatim, in order):" in user
    assert "### SEGMENT 1\nnew segment" in user
    assert "### SEGMENT 2\nchanged line" in user
    assert "DELTA EXTRACTION" in system


def test_suggestion_judge_prompt_without_records_is_unchanged():
    _, user = suggestion_judge_prompt(existing=[], new_items=[])
    assert user == "existing:\n[]\n\nnew_items:\n[]"


def test_suggestion_judge_prompt_includes_records_and_active_tasks():
    system, user = suggestion_judge_prompt(
        existing=[],
        new_items=[{"index": 0, "type": "task", "body_text": "Call amma", "parsed_data": {}}],
        records=[{"kind": "task", "id": "t1", "summary": "Call amma — confirmed"}],
        active_tasks=[{"id": "t2", "title": "Call appa", "status": "confirmed"}],
    )
    assert "matched_record" in system
    assert "EXISTING RECORDS already materialized for this journal day:" in user
    assert "[task:t1] | Call amma — confirmed" in user
    assert "EXISTING TASKS (active or recently completed; for task items):" in user
    assert "t2 | Call appa | confirmed" in user


def test_extraction_prompt_treats_task_update_as_an_approval_only_proposal():
    s = _meal_prompt()
    # The item names the existing task it proposes a change to...
    assert "target_task_id (id of an existing task)" in s
    # ...carries the effort field the materializer applies...
    assert "effort_category" in s
    # ...and must never duplicate or shortcut the change (#217).
    assert "Emit task_update when the entry changes how much an existing task matters" in s
    assert "Never also emit a `task` item for that intent" in s
    assert "the user approves the proposal" in s


def test_task_parse_instruction_mentions_life_area():
    assert "life_area" in TASK_PARSE_INSTRUCTION
    assert "work" in TASK_PARSE_INSTRUCTION
    assert "personal" in TASK_PARSE_INSTRUCTION


def test_extraction_prompt_does_not_offer_triage_flags_as_item_types():
    """A triage flag is a domain hint, not a type the model may return.

    ``journal_reflection`` used to be printed verbatim in the "Domains to
    extract" line; the model echoed it back as an item type and the run died
    with "Unknown extraction type" (prod 2026-10-26).
    """
    system, _ = extraction_prompt(
        "I want to take action instead of staying stuck.",
        {"has_journal_reflection": True},
        [],
        today=date(2026, 10, 26),
    )

    assert "journal_reflection" not in system
    assert "journal reflection" in system
    # The real learning types are still offered when the entry reflects.
    assert '"learning"' in system
    assert '"learning_evidence"' in system


def test_extraction_item_types_all_have_materializers():
    """Every type the prompt offers must be one the registry can materialize.

    Guards the opposite drift: adding a type to the vocabulary without a
    materializer would crash the run exactly like an invented type does.
    """
    from app.ai.prompts import EXTRACTION_ITEM_TYPES
    from app.domains.suggestions.service import REGISTRY

    assert set(EXTRACTION_ITEM_TYPES) <= set(REGISTRY)
