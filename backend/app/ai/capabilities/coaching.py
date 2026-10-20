"""The coaching commitment Capabilities: capture and resolve one promise.

Both are ``always_available=True`` (design record §12 B3). "I'll run Tuesday and
Thursday" routes to the fitness namespace via "run" and drops "I'll", so a
routing-scoped coaching tool would be absent on the most natural phrasing; the
coach's own capture/resolve tools must survive per-turn namespace subsetting.

Neither renders a View Component. A lost promise is a silent failure, so the
confirmation is the model's sentence, not a card.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.reasons import CommitmentReason

CommitRefType = Literal["task", "slot", "series", "goal"]


class CommitInput(BaseModel):
    what: str = Field(
        min_length=1,
        max_length=2000,
        description="The promise in the user's own words, e.g. 'run twice this week'.",
    )
    ref_type: CommitRefType | None = Field(
        default=None,
        description="Optional typed thing the promise hangs off: task, slot, series or goal.",
    )
    ref_id: str | None = Field(default=None, description="Id of the linked record.")
    due_at: date | None = Field(
        default=None, description="Optional local date the promise should be true."
    )
    check_back_at: date | None = Field(
        default=None,
        description=(
            "Optional local date the coach may first ask about it. Defaults to the day "
            "after due_at, or tomorrow when the promise has no date."
        ),
    )
    confidence: int | None = Field(
        default=None, ge=1, le=5, description="Optional 1-5, only if the user stated it."
    )
    note: str | None = Field(default=None, description="Optional free-text note.")


class CommitOutput(BaseModel):
    commitment_id: str
    status: str
    due_at: date | None
    check_back_at: date


@typed_runner(CommitInput)
async def _run_commit(context: CapabilityContext, params: CommitInput) -> CapabilityResult:
    commitment = await commitments_service.create_commitment(
        context.db,
        context.user_id,
        what=params.what,
        origin="conversation",
        ref_type=params.ref_type,
        ref_id=params.ref_id,
        due_at=params.due_at,
        check_back_at=params.check_back_at,
        confidence=params.confidence,
        note=params.note,
        source_message_id=context.message_id,
        today=context.today,
    )
    output = CommitOutput(
        commitment_id=commitment.id,
        status=commitment.status,
        due_at=commitment.due_at,
        check_back_at=commitment.check_back_at,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


commit_capability = Capability(
    name="coaching.commit",
    description=(
        "Store a promise the user made about the future, in their own words. Call it "
        'as soon as the user commits to something ("I\'ll run Tuesday and Thursday"), '
        "whether or not it is also scheduled; pass ref_type/ref_id when the promise "
        "hangs off a task, slot, series or goal. Do not call it for a passing wish."
    ),
    input_schema=CommitInput,
    output_schema=CommitOutput,
    permission_scope=PermissionScope.write,
    run=_run_commit,
    always_available=True,
)


class ResolveInput(BaseModel):
    commitment_id: str = Field(description="Id of the commitment to resolve.")
    status: Literal["kept", "moved", "dropped"] = Field(
        description="Terminal status: kept, moved or dropped."
    )
    reason: CommitmentReason | None = Field(
        default=None,
        description=(
            "Required unless the promise was kept. One of: no-cue, capacity, too-hard, "
            "unclear, avoidance, no-longer-matters, context-changed, replaced."
        ),
    )
    note: str | None = Field(default=None, description="Optional free-text note.")
    replaced_by: str | None = Field(
        default=None, description="Optional id of the commitment that replaced this one."
    )


class ResolveOutput(BaseModel):
    commitment_id: str
    status: str
    reason: str | None


@typed_runner(ResolveInput)
async def _run_resolve(context: CapabilityContext, params: ResolveInput) -> CapabilityResult:
    commitment = await commitments_service.resolve_commitment(
        context.db,
        context.user_id,
        params.commitment_id,
        status=params.status,
        reason=params.reason,
        note=params.note,
        replaced_by=params.replaced_by,
    )
    output = ResolveOutput(
        commitment_id=commitment.id,
        status=commitment.status,
        reason=commitment.reason,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


resolve_capability = Capability(
    name="coaching.resolve",
    description=(
        "Close a promise the coach is tracking, with what happened: kept, or moved/"
        "dropped plus the reason. A promise is never left silently lapsed. Use the "
        "user's own reason; the reason selects the next coaching move."
    ),
    input_schema=ResolveInput,
    output_schema=ResolveOutput,
    permission_scope=PermissionScope.write,
    run=_run_resolve,
    always_available=True,
)
