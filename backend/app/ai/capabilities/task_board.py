"""The board's single write Capability (#220).

``tasks.board_update`` accepts exactly one gesture per call — ``place`` a card
in a zone (with optional neighbours), ``color`` its tint, or ``restore`` a
crossed-off card — and is the only write registered on ``tasks.whiteboard``.
The gesture semantics and the undo snapshot live in the tasks domain's
``board`` service; this module owns the strict wire shape, so a multi-gesture or
badly-shaped payload is a 422 before anything is written.

The capability is a plain write, so the trust spine auto-applies it and records
its ``tasks.restore`` undo exactly like any other task write.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.ai.capabilities.task_writes import TaskMutationOutput, task_output
from app.domains.tasks import board as board_service


class BoardUpdateInput(BaseModel):
    """One board gesture. The gesture decides which of the other fields are legal."""

    task_id: str = Field(description="Id of the task to move, colour or restore.")
    gesture: Literal["place", "color", "restore"] = Field(
        description="The single board gesture to apply."
    )
    zone: Literal["today", "this_week", "someday"] | None = Field(
        default=None,
        description="Destination zone when placing: 'today', 'this_week' or 'someday'.",
    )
    before_task_id: str | None = Field(
        default=None,
        description="Optional neighbour below the dropped card (the card it should come before).",
    )
    after_task_id: str | None = Field(
        default=None,
        description="Optional neighbour above the dropped card (the card it should come after).",
    )
    color: Literal["cream", "butter", "clay", "sage"] | None = Field(
        default=None,
        description=(
            "Card tint when colouring: 'cream', 'butter', 'clay' or 'sage'. The "
            "field must be present; null restores the automatic zone tint."
        ),
    )
    on_date: date | None = Field(
        default=None,
        description=(
            "Optional target day when placing in 'this_week': it must be after "
            "the board's day and inside the next seven days. Omit for the "
            "board's default (tomorrow) and for every other zone."
        ),
    )

    @model_validator(mode="after")
    def _exactly_one_gesture(self) -> "BoardUpdateInput":
        fields = self.model_fields_set
        if self.gesture == "place":
            if self.zone is None:
                raise ValueError("place requires a zone")
            if "color" in fields:
                raise ValueError("place does not take a color")
            if "on_date" in fields and self.zone != "this_week":
                raise ValueError("on_date is only for this_week placement")
        elif self.gesture == "color":
            extras = sorted({"zone", "before_task_id", "after_task_id", "on_date"} & fields)
            if extras:
                raise ValueError(f"color does not take {', '.join(extras)}")
            if "color" not in fields:
                raise ValueError("color requires the color field (null clears the tint)")
        else:
            extras = sorted(
                {"zone", "before_task_id", "after_task_id", "color", "on_date"} & fields
            )
            if extras:
                raise ValueError(f"restore does not take {', '.join(extras)}")
        return self


@typed_runner(BoardUpdateInput)
async def _run_board_update(
    context: CapabilityContext, params: BoardUpdateInput
) -> CapabilityResult:
    result = await board_service.board_update(
        context.db,
        context.user_id,
        day=context.today,
        task_id=params.task_id,
        gesture=params.gesture,
        zone=params.zone,
        before_task_id=params.before_task_id,
        after_task_id=params.after_task_id,
        color=params.color,
        on_date=params.on_date,
    )
    return CapabilityResult(
        output=task_output(result.task),
        undo=UndoSpec("tasks.restore", result.undo_params),
    )


board_update_capability = Capability(
    name="tasks.board_update",
    description=(
        "Move one board card into today, this week (optionally onto a named "
        "day inside the next seven days) or someday, reorder it among its "
        "neighbours, set or clear its colour, or restore a crossed-off card. "
        "Applies immediately and can be undone."
    ),
    input_schema=BoardUpdateInput,
    output_schema=TaskMutationOutput,
    permission_scope=PermissionScope.write,
    run=_run_board_update,
)
