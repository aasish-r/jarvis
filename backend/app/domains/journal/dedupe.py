"""Deterministic dedupe for extracted journal items (replaces the second judge).

The Journal used to run a second LLM judge (``app.ai.suggestion_judge``) over
every extraction run to answer four questions: is this item a repeat inside one
model response, does this entry already have it as a suggestion, is it already
materialized as a real row for this entry, and (for a measured value) does a
newer extracted value replace the old row. That judge was deleted in phase B of
#311: the *task duplicate policy* belongs to the one task-creation service
(ADR-0039/ADR-0051, ``app.domains.tasks.creation.find_similar_tasks``), and the
rest is deterministic bookkeeping that does not need a model call — it compares
the item to rows the user can see in the database.

This module is that bookkeeping. It is pure: the caller supplies the entry's
existing suggestions and its already-materialized records, and it returns one
decision per item. A decision can name:

* ``duplicate_of_new_index`` — a verbatim repeat of an earlier item in the same
  run (normalized ``(type, body_text)``);
* ``match_id`` — the entry's own suggestion with the same normalized
  ``(type, body_text)`` (reconcile then keeps/updates/skips by its status);
* ``matched_record`` — a record already derived from this entry (by the record's
  identity labels) plus ``merge_preferred`` when a changed one-per-entry
  measurement (sleep/weight) should replace it.

Cross-day task duplicates are deliberately **not** matched here: the
materializer hands every extracted task create to the one creation service,
which asks the same duplicate question as every other entry point and stages the
review envelope. A staged (low-confidence) task is not a write, so there is no
duplicate policy to apply yet — the bell is the review surface.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: Extraction modes. ``live`` is the ordinary write-time path: a confident item is
#: materialized and the rest waits in the bell. ``backfill`` reconciles an old
#: entry for review only — it stages the entry's pending action items as ordinary
#: suggestions and never materializes history silently. Defined here with the
#: dedupe policy and re-exported by ``journal.service``.
LIVE_MODE = "live"
BACKFILL_MODE = "backfill"

#: item type -> the receipt/record kind it materializes into.
ITEM_RECORD_KIND = {
    "task": "task",
    "workout": "workout",
    "meal": "meal",
    "meal_skip": "meal",
    "weight": "weight",
    "sleep": "sleep",
    "mood": "mental",
    "mental": "mental",
    "event": "event",
    "fitness_milestone": "event",
    "goal_progress": "goal_progress",
    "learning": "learning",
    "learning_evidence": "learning_evidence",
    "physical_health_issue": "health",
    "mental_health_issue": "health",
}

#: Measured kinds that are naturally one-per-entry: a changed value re-extracted
#: from the same entry replaces the row instead of adding a second measurement.
#: Meals/workouts/moods can legitimately repeat in one entry, so they are not
#: replaced — an edited one is additive and the user can remove the stale row.
REPLACE_ONE_PER_ENTRY = frozenset({"sleep", "weight"})


@dataclass(frozen=True)
class DedupeDecision:
    new_index: int
    match_id: str | None = None
    merge_preferred: Literal["new", "existing"] | None = None
    matched_record: dict | None = None
    duplicate_of_new_index: int | None = None


def _normalize(text: str | None) -> str:
    return " ".join((text or "").lower().split())


def _labels(item) -> set[str]:
    parsed = item.parsed_data or {}
    labels = {_normalize(item.body_text)}
    for key in (
        "title",
        "description",
        "meal_name",
        "note",
        "summary",
        "exercise_name",
        "log_type",
        "session_type",
    ):
        value = parsed.get(key)
        if isinstance(value, str) and value.strip():
            labels.add(_normalize(value))
    labels.discard("")
    return labels


def dedupe_extracted_items(
    items: list,
    *,
    existing: list,
    derived: list[dict],
    mode: str = LIVE_MODE,
) -> list[DedupeDecision]:
    """Return one deterministic decision for every extracted item.

    ``existing`` are this entry's ``Suggestion`` rows, ``derived`` the records
    already materialized from this entry as
    ``{kind, id, labels: list[str]}`` (see ``journal.service._dedup_records_context``).
    """
    suggestions_by_key: dict[tuple[str, str], object] = {
        (suggestion.type, _normalize(suggestion.body_text)): suggestion for suggestion in existing
    }

    batch_seen: dict[tuple[str, str], int] = {}
    decisions: list[DedupeDecision] = []
    for index, item in enumerate(items):
        key = (item.type, _normalize(item.body_text))
        record_kind = ITEM_RECORD_KIND.get(item.type)

        # 1. A verbatim repeat inside one model response is one item.
        earlier = batch_seen.get(key)
        if earlier is not None:
            decisions.append(DedupeDecision(new_index=index, duplicate_of_new_index=earlier))
            continue
        batch_seen[key] = index

        # 2. The entry already staged this exact item.
        suggestion = suggestions_by_key.get(key)
        if suggestion is not None:
            merge = None
            parsed = item.parsed_data or {}
            existing_parsed = suggestion.parsed_data or {}
            # Compare only the fields the item itself carries: a staged card can
            # hold bookkeeping the item never has (``similar_task``, ``backfill``,
            # ``source_text``), which must not look like a changed proposal.
            if (
                suggestion.status == "pending"
                and parsed
                and any(existing_parsed.get(field) != value for field, value in parsed.items())
            ):
                # Same sentence, changed structured data: keep one card, fresh.
                merge = "new"
            decisions.append(
                DedupeDecision(new_index=index, match_id=suggestion.id, merge_preferred=merge)
            )
            continue

        # 3. This entry already materialized the item as a real row.
        matching = [
            record
            for record in derived
            if record_kind is not None
            and record.get("kind") == record_kind
            and _labels(item) & {_normalize(label) for label in record.get("labels") or []}
        ]
        if matching:
            decisions.append(
                DedupeDecision(
                    new_index=index,
                    matched_record={"kind": matching[0]["kind"], "id": matching[0]["id"]},
                    merge_preferred="existing",
                )
            )
            continue

        # 4. A changed one-per-entry measurement from the same entry replaces it.
        same_kind = [
            record
            for record in derived
            if record_kind is not None and record.get("kind") == record_kind
        ]
        if mode == LIVE_MODE and record_kind in REPLACE_ONE_PER_ENTRY and len(same_kind) == 1:
            decisions.append(
                DedupeDecision(
                    new_index=index,
                    matched_record={"kind": same_kind[0]["kind"], "id": same_kind[0]["id"]},
                    merge_preferred="new",
                )
            )
            continue

        decisions.append(DedupeDecision(new_index=index))

    return decisions
