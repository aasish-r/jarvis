"""Tell Jarvis what some payments were, instead of selecting them (#574).

``finance.annotate_transactions`` resolves a plain description (a date or range,
optional payees or Heads, optional rows to leave out) to the owner's spending
rows and writes one change to all of them: a Tag (an occasion), a Head (a kind
of spending) or a Comment (anything else). The model picks the field. Each row
goes through ``service.update_transaction`` exactly as ``finance.update_expense``
does, so payee rules, effects and Memory distilling are unchanged; the whole
batch is one Undo (``finance.restore_transactions``, hidden).

Payments carry a date and no time of day, so "Saturday evening" can only mean
that date, narrowed by payee when the owner names one. The statement says so.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.domains.finance import service
from app.domains.finance.models import FinanceTransaction
from app.domains.finance.money import format_inr
from app.domains.finance.normalize import MAX_TAGS, normalize_tag

MAX_ROWS = 50
_FIELD_NAMES = {"tag": "Tag", "head": "Head", "comment": "Comment"}


class AnnotateInput(BaseModel):
    date_from: date = Field(description="First day of the payments (the day itself for one day).")
    date_to: date | None = Field(default=None, description="Last day; omit for one day.")
    merchants: list[str] = Field(
        default_factory=list,
        description="Payee words that narrow the match (title, merchant or counterparty).",
    )
    heads: list[str] = Field(default_factory=list, description="Head names that narrow the match.")
    exclude_ids: list[str] = Field(default_factory=list, description="Rows to leave out.")
    field: Literal["tag", "head", "comment"] = Field(
        description=(
            "tag: an occasion ('party'). head: a kind of spending ('Dining'). "
            "comment: anything else, who or why ('for dad')."
        )
    )
    value: str = Field(min_length=1, max_length=200)
    time_of_day: str | None = Field(
        default=None,
        description="The owner's 'evening' or 'morning', echoed back: payments have no time.",
    )


class AnnotatedRow(BaseModel):
    id: str
    date: date
    title: str
    amount_label: str


class AnnotateOutput(BaseModel):
    field: str
    """Which field was written: Tag, Head or Comment."""
    value: str
    count: int
    rows: list[AnnotatedRow]
    statement: str
    """How the rows were matched, in plain words. Say it in the reply."""
    skipped: int = 0
    """Matching rows left alone (waiting on a Money question, or already full)."""


def _title(row: FinanceTransaction) -> str:
    return row.title or row.merchant or row.counterparty or "Payment"


def _matches(row: FinanceTransaction, words: list[str]) -> bool:
    if not words:
        return True
    text = " ".join((value or "").lower() for value in (row.title, row.merchant, row.counterparty))
    return any(word in text for word in words)


def _statement(params: AnnotateInput, count: int, skipped: int, heads: list[str]) -> str:
    end = params.date_to or params.date_from
    span = (
        f"{params.date_from:%a %d %b}"
        if end == params.date_from
        else f"{params.date_from:%d %b} to {end:%d %b}"
    )
    how = f"on {span}"
    if params.merchants:
        how += f" from {', '.join(params.merchants)}"
    if heads:
        how += f" in {', '.join(heads)}"
    parts = [f"Matched {count} payment{'s' if count != 1 else ''} {how}."]
    if params.time_of_day:
        parts.append(
            f"Payments have no time of day, so I matched the whole date, not the "
            f"{params.time_of_day}."
        )
    if skipped:
        parts.append(f"Left {skipped} alone (waiting on a question, or already full).")
    return " ".join(parts)


def _summarize(params: AnnotateInput) -> str:
    return f"Set {_FIELD_NAMES[params.field]} '{params.value[:40]}' on payments"


@typed_runner(AnnotateInput)
async def _run_annotate(context: CapabilityContext, params: AnnotateInput) -> CapabilityResult:
    db, user_id = context.db, context.user_id
    date_to = params.date_to or params.date_from
    if date_to < params.date_from:
        raise ValueError("date_to is before date_from.")
    head_ids: set[str] = set()
    head_names: list[str] = []
    for name in params.heads:
        head = await service.resolve_head(db, user_id, name=name, create=False)
        if head is None:
            raise ValueError(f"Head '{name}' was not found.")
        head_ids.add(head.id)
        head_names.append(head.name)
    target_head = None
    tag = None
    if params.field == "head":
        target_head = await service.resolve_head(db, user_id, name=params.value, create=False)
        if target_head is None:
            raise ValueError(f"Head '{params.value}' was not found.")
    elif params.field == "tag":
        tag = normalize_tag(params.value)
        if tag is None:
            raise ValueError("That tag has no letters or digits.")
    words = [word.strip().lower() for word in params.merchants if word.strip()]
    candidates = await service.list_transactions(
        db,
        user_id,
        date_from=params.date_from,
        date_to=date_to,
        direction="expense",
        limit=500,
    )
    excluded = set(params.exclude_ids)
    matched = [
        row
        for row in candidates
        if row.id not in excluded
        and _matches(row, words)
        and (not head_ids or row.head_id in head_ids)
    ]
    if len(matched) > MAX_ROWS:
        raise ValueError(
            f"That matches {len(matched)} payments; narrow it by date or payee "
            f"(at most {MAX_ROWS})."
        )
    changes: list[dict[str, Any]] = []
    rows: list[AnnotatedRow] = []
    skipped = 0
    for row in matched:
        before: Any
        after: Any
        data: dict[str, Any]
        if row.status == "needs_review":
            skipped += 1
            continue
        if params.field == "tag":
            before = list(row.tags or [])
            if tag in before:
                after = before
            elif len(before) >= MAX_TAGS:
                skipped += 1
                continue
            else:
                after = [*before, tag]
            data = {"tags": after}
        elif params.field == "head":
            before = row.head_id
            after = target_head.id  # type: ignore[union-attr]
            data = {"head_id": after}
        else:
            before = row.note
            comment = params.value.strip()
            after = comment if not before or comment in before else f"{before}; {comment}"
            data = {"note": after}
        if before != after:
            await service.update_transaction(db, user_id, row, data)
            changes.append({"id": row.id, "field": params.field, "before": before, "after": after})
        rows.append(
            AnnotatedRow(
                id=row.id,
                date=row.occurred_on,
                title=_title(row),
                amount_label=format_inr(row.my_share_minor),
            )
        )
    output = AnnotateOutput(
        field=_FIELD_NAMES[params.field],
        value=params.value.strip(),
        count=len(rows),
        rows=rows,
        statement=_statement(params, len(rows), skipped, head_names),
        skipped=skipped,
    )
    undo = (
        UndoSpec(capability="finance.restore_transactions", params={"changes": changes})
        if changes
        else None
    )
    return CapabilityResult(output=output.model_dump(mode="json"), undo=undo)


finance_annotate_transactions_capability = Capability(
    name="finance.annotate_transactions",
    label="Tag payments",
    memory_domain="money",
    description=(
        "Change several spending rows at once from a description: 'Saturday evening was a "
        "party at home', 'the Swiggy ones yesterday were for dad', 'make those Dining'. Give "
        "the date(s) and any payees/Heads, and ONE change: an occasion is a tag, a kind of "
        "spending is a head, anything else a comment. Payments have no time of day, so "
        "'evening' only means that date: say so. Reply with the statement, the rows and "
        "amounts as text. One Undo restores them all."
    ),
    input_schema=AnnotateInput,
    output_schema=AnnotateOutput,
    permission_scope=PermissionScope.write,
    run=_run_annotate,
    summarize=_summarize,
)


# --- Undo: finance.restore_transactions (hidden) --------------------------------


class RestoreChange(BaseModel):
    id: str
    field: Literal["tag", "head", "comment"]
    before: Any = None
    after: Any = None


class RestoreTransactionsInput(BaseModel):
    changes: list[RestoreChange]


class RestoreTransactionsOutput(BaseModel):
    restored: bool
    rows_restored: int = 0
    rows_kept: int = 0
    """Rows edited since, which keep the newer value."""


_COLUMN = {"tag": "tags", "head": "head_id", "comment": "note"}
_DATA_KEY = {"tag": "tags", "head": "head_id", "comment": "note"}


@typed_runner(RestoreTransactionsInput)
async def _run_restore(
    context: CapabilityContext, params: RestoreTransactionsInput
) -> CapabilityResult:
    """Put each row's field back, but only while it still holds what the batch wrote."""
    db, user_id = context.db, context.user_id
    restored = kept = 0
    for change in params.changes:
        row = await service.get_transaction(db, user_id, change.id)
        if row is None:
            kept += 1
            continue
        current = getattr(row, _COLUMN[change.field])
        if change.field == "tag":
            current = list(current or [])
        if current != change.after:
            kept += 1
            continue
        await service.update_transaction(
            db, user_id, row, {_DATA_KEY[change.field]: change.before}, owner_edit=False
        )
        restored += 1
    output = RestoreTransactionsOutput(
        restored=bool(restored), rows_restored=restored, rows_kept=kept
    )
    return CapabilityResult(output=output.model_dump())


finance_restore_transactions_capability = Capability(
    name="finance.restore_transactions",
    description=(
        "Internal: put payments back as they were before finance.annotate_transactions. "
        "Used only to undo that batch and never called directly."
    ),
    input_schema=RestoreTransactionsInput,
    output_schema=RestoreTransactionsOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore,
    hidden=True,
)
