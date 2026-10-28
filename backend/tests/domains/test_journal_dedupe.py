"""Deterministic extraction dedupe (replaces the deleted second judge).

The Journal no longer runs an LLM judge over extraction output (phase B of
#311): the one task-creation service owns the duplicate *question* for task
writes (ADR-0039/ADR-0051), and this module owns the deterministic bookkeeping —
verbatim repeats in one run, the entry's own staged suggestions, and rows the
entry already materialized. These tests pin that boundary.

Semantic duplicate detection itself is tested where it now lives:
``tests/test_task_similarity.py`` for the judge and
``tests/test_one_task_creation_path.py`` for policy parity across entry points.
"""

from __future__ import annotations

from app.ai.schemas import ExtractedItem
from app.domains.journal.dedupe import (
    BACKFILL_MODE,
    LIVE_MODE,
    DedupeDecision,
    dedupe_extracted_items,
)


class _FakeSuggestion:
    def __init__(self, id: str, type: str, status: str, body_text: str, parsed: dict | None = None):
        self.id = id
        self.type = type
        self.status = status
        self.body_text = body_text
        self.parsed_data = parsed or {}


def _item(
    body_text: str,
    *,
    type: str = "task",
    parsed: dict | None = None,
    confidence: float = 0.9,
) -> ExtractedItem:
    return ExtractedItem(
        type=type,
        body_text=body_text,
        parsed_data=parsed if parsed is not None else {"title": body_text, "priority": 3},
        confidence=confidence,
    )


def _record(kind: str, record_id: str, *labels: str) -> dict:
    return {"kind": kind, "id": record_id, "summary": "", "labels": list(labels)}


def _by_index(decisions: list[DedupeDecision]) -> dict[int, DedupeDecision]:
    return {decision.new_index: decision for decision in decisions}


def test_verbatim_repeat_in_one_run_is_one_item():
    decisions = dedupe_extracted_items(
        [_item("Finalise maid"), _item("  finalise   MAID ")], existing=[], derived=[]
    )
    assert decisions[0].duplicate_of_new_index is None
    assert decisions[1].duplicate_of_new_index == 0


def test_a_lone_item_has_no_decision():
    decisions = dedupe_extracted_items([_item("Call amma")], existing=[], derived=[])
    assert decisions == [DedupeDecision(new_index=0)]


def test_existing_pending_suggestion_is_matched_and_kept():
    suggestion = _FakeSuggestion("s1", "task", "pending", "Call amma", parsed={})
    decisions = dedupe_extracted_items(
        [_item("Call amma", parsed={"title": "Call amma", "priority": 3})],
        existing=[suggestion],
        derived=[],
    )
    # Same sentence, changed structured data -> keep one card but refresh it.
    assert decisions[0].match_id == "s1"
    assert decisions[0].merge_preferred == "new"


def test_existing_pending_suggestion_with_identical_data_is_skipped():
    suggestion = _FakeSuggestion(
        "s1", "task", "pending", "Call amma", parsed={"title": "Call amma", "priority": 3}
    )
    decisions = dedupe_extracted_items([_item("Call amma")], existing=[suggestion], derived=[])
    assert decisions[0].match_id == "s1"
    assert decisions[0].merge_preferred is None


def test_resolved_suggestions_are_matched_not_recreated():
    for status in ("approved", "dismissed"):
        suggestion = _FakeSuggestion("s1", "task", status, "Call amma")
        decisions = dedupe_extracted_items([_item("Call amma")], existing=[suggestion], derived=[])
        assert decisions[0].match_id == "s1"
        assert decisions[0].merge_preferred is None


def test_a_row_this_entry_materialized_is_recognised_by_its_label():
    decisions = dedupe_extracted_items(
        [_item("Call amma", parsed={"title": "Call amma", "priority": 3})],
        existing=[],
        derived=[_record("task", "t1", "Call amma")],
    )
    assert decisions[0].matched_record == {"kind": "task", "id": "t1"}
    assert decisions[0].merge_preferred == "existing"


def test_a_changed_one_per_entry_measurement_replaces_the_row():
    decisions = dedupe_extracted_items(
        [_item("Slept 5 hours", type="sleep")],
        existing=[],
        derived=[_record("sleep", "sl1")],
    )
    assert decisions[0].matched_record == {"kind": "sleep", "id": "sl1"}
    assert decisions[0].merge_preferred == "new"


def test_a_changed_meal_is_additive_not_a_replacement():
    decisions = dedupe_extracted_items(
        [_item("Had dinner", type="meal")],
        existing=[],
        derived=[_record("meal", "m1", "rice and dal")],
    )
    assert decisions[0].matched_record is None
    assert decisions[0].merge_preferred is None


def test_backfill_never_replaces_a_historical_measurement():
    decisions = dedupe_extracted_items(
        [_item("Slept 5 hours", type="sleep")],
        existing=[],
        derived=[_record("sleep", "sl1")],
        mode=BACKFILL_MODE,
    )
    assert decisions[0].matched_record is None


def test_a_cross_day_task_duplicate_is_not_matched_here():
    """The one task-creation service owns that question; dedupe stays source-scoped."""
    decisions = dedupe_extracted_items(
        [_item("Call amma")],
        existing=[],
        derived=[_record("sleep", "sl1")],
        mode=LIVE_MODE,
    )
    assert decisions[0].matched_record is None


def test_workout_identity_matches_by_exercise_name():
    decisions = dedupe_extracted_items(
        [_item("Ran 5k", type="workout", parsed={"log_type": "run", "exercise_name": "5k run"})],
        existing=[],
        derived=[_record("workout", "w1", "5k run")],
    )
    assert decisions[0].matched_record == {"kind": "workout", "id": "w1"}


def test_every_item_gets_exactly_one_decision():
    items = [_item("A"), _item("B"), _item("A", type="event")]
    decisions = dedupe_extracted_items(items, existing=[], derived=[])
    assert [decision.new_index for decision in decisions] == [0, 1, 2]
    assert all(decision.duplicate_of_new_index is None for decision in decisions)


def test_today_is_not_part_of_the_dedupe_contract():
    """Sanity: the module is pure — same inputs, same decisions."""
    item = _item("Weight 72.4kg", type="weight", parsed={"weight_kg": 72.4, "date": "2026-10-28"})
    first = dedupe_extracted_items(
        [item], existing=[], derived=[_record("weight", "w1")], mode=LIVE_MODE
    )
    second = dedupe_extracted_items(
        [item], existing=[], derived=[_record("weight", "w1")], mode=LIVE_MODE
    )
    assert first == second
