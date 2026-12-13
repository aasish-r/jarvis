"""Wire shape of ``GET /api/health/page`` and the card-builder contract (#555).

The frontend mirror is ``frontend/src/types/healthPage.ts``; change both together.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

#: Stable card keys. A condition card's key is ``condition:<health issue id>``.
EVERYDAY_KEYS = ("weight", "food", "sleep", "activity")
CYCLE_KEY = "cycle"
CONDITION_PREFIX = "condition:"

CardKind = Literal["weight", "food", "sleep", "activity", "cycle", "condition"]
ChartForm = Literal["line", "bars", "heatmap", "weekly_bars", "cycle_lengths"]
#: Where a footer item leads. ``visit_brief:<id>``, ``goal:<id>`` and ``episodes:<id>``
#: (a condition's Episodes ▾, opened in place) carry an id.
FooterLink = (
    str  # "day_meals" | "day_workouts" | "visit_brief:<id>" | "goal:<id>" | "episodes:<id>"
)


class ChartPoint(BaseModel):
    """One mark on a card's chart. ``x`` is an ISO date (or week start); ``y`` may be
    missing for a gap. ``row``/``col`` place a heatmap cell; ``highlight`` marks today."""

    x: str
    y: float | None = None
    row: int | None = None
    col: int | None = None
    highlight: bool = False


class CardChart(BaseModel):
    form: ChartForm
    #: Written at the chart's left, e.g. "30 days", "14 nights", "13 weeks".
    range_label: str
    points: list[ChartPoint] = Field(default_factory=list)
    #: Dashed target line (goal, daily kcal target, sleep target), when there is one.
    target: float | None = None
    unit: str | None = None


class FooterItem(BaseModel):
    text: str
    link: FooterLink | None = None


class GoalHabit(BaseModel):
    title: str
    done: int
    planned: int


class CardGoal(BaseModel):
    """An active goal whose ``measure`` this card shows (AC20)."""

    id: str
    name: str
    #: e.g. "1.7 of 4.1 kg lost"; ``None`` until there is data (AC23).
    progress: str | None = None
    pace: Literal["on", "behind"] | None = None
    habits: list[GoalHabit] = Field(default_factory=list)


class HealthCard(BaseModel):
    key: str
    kind: CardKind
    title: str
    #: The latest value, already formatted ("72.4 kg", "1,640 kcal", "3 this week").
    value: str | None = None
    #: One sentence computed from the card's data (never a model call in loop 1).
    sentence: str | None = None
    chart: CardChart | None = None
    footer: list[FooterItem] = Field(default_factory=list)
    #: Shown when the card has nothing for today: what to tell Jarvis (AC17, AC23).
    empty_line: str | None = None
    #: Conditions only: "Body" (physical) or "Mind" (mental).
    chip: Literal["Body", "Mind"] | None = None
    pinned: bool = False
    needs_attention: bool = False
    last_activity: date | None = None
    goal: CardGoal | None = None


class TodayFigure(BaseModel):
    text: str
    card_key: str | None = None


class AttentionRow(BaseModel):
    text: str
    card_key: str | None = None
    brief_id: str | None = None


class HiddenCard(BaseModel):
    key: str
    title: str


class HealthPrompt(BaseModel):
    """A line above the composer on Health (AC18/AC19). A tip carries ``tip_key``."""

    text: str
    kind: Literal["prompt", "tip"] = "prompt"
    tip_key: str | None = None


class ResolvedCondition(BaseModel):
    """A condition marked Done: named on the quiet line, with its id for Reopen."""

    id: str
    title: str


class HealthPageResponse(BaseModel):
    owner_id: str
    is_owner: bool
    generated_at: datetime
    #: At most 3; absent (empty) when nothing needs attention.
    needs_attention: list[AttentionRow] = Field(default_factory=list)
    #: At most 4 figures, goal-linked first.
    today: list[TodayFigure] = Field(default_factory=list)
    cards: list[HealthCard] = Field(default_factory=list)
    hidden: list[HiddenCard] = Field(default_factory=list)
    #: Resolved conditions (id + title), for the one "Resolved: …" line with Reopen.
    resolved: list[ResolvedCondition] = Field(default_factory=list)
    #: True when the owner has no health data at all (AC10).
    day_one: bool = False
    #: Owner only; empty for a shared viewer.
    prompts: list[HealthPrompt] = Field(default_factory=list)


class CardPlacement(BaseModel):
    """Body of ``PUT /api/health/page/cards/{key}``; omitted fields keep their value."""

    pinned: bool | None = None
    hidden: bool | None = None


@dataclass(frozen=True)
class PageScope:
    """Who is looking at whose record, resolved once by the router.

    ``is_owner`` viewers see every card. A shared viewer sees condition cards, and
    the Cycle card only when ``period_visible`` (owner decision, #555 plan):
    everyday cards stay owner-only in loop 1.
    """

    owner_id: str
    viewer_id: str
    today: date
    period_visible: bool

    @property
    def is_owner(self) -> bool:
        return self.owner_id == self.viewer_id


@dataclass
class BuiltCards:
    """What one builder contributes. Builders never order, pin or hide."""

    cards: list[HealthCard]
    today: list[TodayFigure]
    attention: list[AttentionRow]
    resolved: list[ResolvedCondition]

    @classmethod
    def empty(cls) -> BuiltCards:
        return cls(cards=[], today=[], attention=[], resolved=[])


class CardBuilder(Protocol):
    async def __call__(self, db: AsyncSession, scope: PageScope) -> BuiltCards: ...
