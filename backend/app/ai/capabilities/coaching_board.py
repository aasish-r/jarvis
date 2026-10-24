"""The board-context read Capability for coach discussions (#3, round 3).

When the user opens a conversation about their whiteboard or one of the coach's
board suggestions ("can we talk about …"), the Assistant needs the same grounded
picture the board shows: the day's counts, TODAY's cards, SOMEDAY's cards with
the coach's reasons, and the Coach order. This Capability exposes that read from
``tasks.whiteboard`` — no writes, no signal state, owner-scoped, user-local Clock.
"""

from datetime import date as date_type

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.tasks.whiteboard import read_whiteboard


class BoardContextInput(BaseModel):
    date: str | None = Field(
        default=None,
        description="Day to read as YYYY-MM-DD. Defaults to the user's local today.",
    )


class BoardContextCounts(BaseModel):
    today: int
    this_week: int
    someday: int
    crossed_off: int


class BoardContextTodayCard(BaseModel):
    reference: str
    title: str
    life_area: str
    estimated_minutes: int | None
    carried_days: int


class BoardContextSomedayCard(BaseModel):
    reference: str
    title: str
    reason: str


class BoardContextCoachOrderEntry(BaseModel):
    task_id: str
    reference: str
    reason: str


class BoardContextOutput(BaseModel):
    date: str
    counts: BoardContextCounts
    today: list[BoardContextTodayCard]
    someday: list[BoardContextSomedayCard]
    coach_order: list[BoardContextCoachOrderEntry]


@typed_runner(BoardContextInput)
async def _run(context: CapabilityContext, params: BoardContextInput) -> CapabilityResult:
    if params.date is not None:
        try:
            day = date_type.fromisoformat(params.date)
        except ValueError as exc:
            raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc
    else:
        day = context.today

    board = await read_whiteboard(context.db, context.user_id, day=day, order="coach")
    coach_order = board.coach_order or []
    reasons = {entry.task_id: entry.reason for entry in coach_order}
    references = {card.task_id: card.reference for card in board.zones.someday}
    output = BoardContextOutput(
        date=day.isoformat(),
        counts=BoardContextCounts(
            today=board.counts.today,
            this_week=board.counts.this_week,
            someday=board.counts.someday,
            crossed_off=board.counts.crossed_off,
        ),
        today=[
            BoardContextTodayCard(
                reference=card.reference,
                title=card.title,
                life_area=card.life_area,
                estimated_minutes=card.estimated_minutes,
                carried_days=card.carried_days,
            )
            for card in board.zones.today
        ],
        someday=[
            BoardContextSomedayCard(
                reference=card.reference,
                title=card.title,
                reason=reasons.get(card.task_id, ""),
            )
            for card in board.zones.someday
        ],
        coach_order=[
            BoardContextCoachOrderEntry(
                task_id=entry.task_id,
                reference=references.get(entry.task_id, ""),
                reason=entry.reason,
            )
            for entry in coach_order
        ],
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


board_context_capability = Capability(
    name="coaching.board_context",
    description=(
        "Read the user's whiteboard as grounding for a coach discussion: the "
        "day's counts, TODAY's cards (reference, title, life area, estimate, "
        "carried days), SOMEDAY's cards with the coach's reasons, and the Coach "
        "order. Use it whenever the user talks about their board or one of the "
        "coach's board suggestions, then give one concrete recommendation."
    ),
    input_schema=BoardContextInput,
    output_schema=BoardContextOutput,
    permission_scope=PermissionScope.read,
    run=_run,
)
