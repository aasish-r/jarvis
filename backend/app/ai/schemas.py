from datetime import date, time
from typing import Literal

from pydantic import BaseModel, Field

LifeArea = Literal["work", "personal"]


class ExtractedTask(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: str | None = None
    ai_reasoning: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    life_area: LifeArea = "personal"


class ExtractedFitness(BaseModel):
    log_type: str
    date: str | None = None
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool = False
    notes: str | None = None


class IngredientExtraction(BaseModel):
    raw_text: str  # "200g low fat paneer"
    name: str  # "paneer"
    qty: float
    unit: str  # g | ml | piece | tbsp | tsp | cup | bowl | slice | spray | shot | ...
    food_hint: str | None = None  # "rice_cooked", "oil", "onion"
    # Conversion factor for unusual units the system doesn't know natively
    # (e.g. "spray" of oil ≈ 0.25g). When the LLM uses a non-standard unit,
    # it MUST provide this so calories can be computed without falling back
    # to a food's serving_weight_g (which produces absurd totals — see
    # systematic-debugging session 2026-05-20).
    grams_per_unit: float | None = None
    kcal_user_declared: float | None = None  # explicit kcal stated by user ("300 cal chips")


class ExtractedNutrition(BaseModel):
    # meal_type is permissive at the schema layer because LLM output is
    # unpredictable — a None here historically slipped straight through to
    # `nutrition_logs.meal_type` (NOT NULL) and produced a 500. The gating
    # logic in `app.ai.enrich.is_low_quality_meal_extraction` decides whether
    # to auto-commit or stage for review.
    meal_type: str | None = None
    date: str | None = None
    meal_name: str | None = None
    description: str | None = None
    consumed_at_time: str | None = None  # "HH:MM"
    ingredients: list[IngredientExtraction] = []
    is_cheat_meal: bool = False
    # Meal-level explicit kcal: set when the user states ONE total for the whole
    # meal ("290 cal of salad with paneer, corn, broccoli"). Enrichment uses
    # this as authoritative total_kcal and scales per-ingredient kcal/macros
    # proportionally — preventing the LLM from emitting both a phantom parent
    # ingredient AND children (the 290→714 double-count seen in prod 2026-05-20).
    meal_kcal_user_declared: float | None = None
    # Portion math (Phase 4 / SPEC-2): all three default to None.
    # - prepared_total_g: NOT populated by the LLM (D-07); enrichment fills it
    #   from sum(ingredient.grams_equivalent). Field exists here so enrichment
    #   can write it via the same parsed_data shape.
    # - consumed_g: explicit grams the user ate from the prepared composition.
    # - consumed_fraction: fractional cue (e.g. 0.5 for "had half of the salad");
    #   enrichment resolves it into an absolute consumed_g via prepared_total_g.
    #   Declared here because Pydantic v2 strips extras silently.
    prepared_total_g: float | None = None
    consumed_g: float | None = None
    consumed_fraction: float | None = None
    notes: str | None = None
    water_ml: int | None = None


class ExtractedFitnessMilestone(BaseModel):
    title: str
    category: str | None = None  # body_composition | landmark_weight | strength | endurance
    notes: str | None = None


class ExtractedSleep(BaseModel):
    bed_time: str | None = None
    wake_time: str | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None


class ExtractedMental(BaseModel):
    session_type: str
    duration_minutes: int | None = None
    mood_score: int | None = None
    energy_level: int | None = None
    distraction_count: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None


class ExtractedEvent(BaseModel):
    event_type: str
    category: str | None = None
    title: str
    data: dict = {}


class ExtractedGoalProgress(BaseModel):
    goal_id: str
    note: str
    sentiment: int = 3


class ExtractionResult(BaseModel):
    tasks: list[ExtractedTask] = []
    physical_fitness: list[ExtractedFitness] = []
    nutrition: list[ExtractedNutrition] = []
    sleep: list[ExtractedSleep] = []
    mental_fitness: list[ExtractedMental] = []
    generic_events: list[ExtractedEvent] = []
    goal_progress: list[ExtractedGoalProgress] = []


class TriageResult(BaseModel):
    has_tasks: bool = False
    has_fitness: bool = False
    has_nutrition: bool = False
    has_sleep: bool = False
    has_mental: bool = False
    has_events: bool = False
    has_goal_progress: bool = False
    has_task_action: bool = False
    has_journal_reflection: bool = False
    has_physical_health_issues: bool = False
    has_mental_health_issues: bool = False


class ExtractedItem(BaseModel):
    type: str  # "task", "workout", "meal", "sleep", "mood", "mental", "event"
    body_text: str
    parsed_data: dict = {}
    goal_id: str | None = None
    confidence: float = Field(ge=0, le=1)


class FullExtractionResult(BaseModel):
    items: list[ExtractedItem] = []


class DailyReflectionResult(BaseModel):
    narrative: str
    reflection_question: str


class MonthlyReflectionResult(BaseModel):
    narrative: str
    reflection_question: str


class WeeklySummaryResult(BaseModel):
    """The weekly narrative.

    The task list is the only record of what the user planned; the summary
    does not extract or duplicate it.
    """

    narrative: str
    patterns: list[dict] = []
    wins: list[str] | None = None
    reflection_question: str


class ParsedRepeat(BaseModel):
    """The schedule language a quick-add sentence may carry (T9 #245).

    Deliberately loose: the task parser's audit step normalises this against the
    task domain's repeat vocabulary and drops anything unusable, so a malformed
    guess degrades to a draft the user can edit in the repeat control instead of
    blocking quick-add. Absent/null means the sentence had no schedule language.
    """

    cadence: str | None = None
    period: str | None = None
    target_count: int | None = None
    freq: str | None = None
    interval: int | None = None
    weekdays: list[int] | None = None
    month_day: int | None = None
    until: str | None = None
    count: int | None = None


class ParsedTask(BaseModel):
    title: str
    priority: int = 3
    due_date: str | None = None
    scheduled_date: str | None = None
    scheduled_time: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    goal_id: str | None = None
    life_area: LifeArea = "personal"
    ai_reasoning: str | None = None
    #: Optional repeat rule derived from schedule language ("work out every day").
    repeat: ParsedRepeat | None = None


class ArrangementItem(BaseModel):
    task_id: str
    suggested_date: str
    suggested_time: str | None = None
    reasoning: str


class WeekPlanResult(BaseModel):
    week_summary: str = ""
    arrangements: list[ArrangementItem] = []


class JudgeDecision(BaseModel):
    new_index: int
    match_id: str | None = None
    merge_preferred: Literal["new", "existing"] | None = None
    # {"kind": <kind>, "id": <row id>} when the item duplicates an already
    # materialized record for the journal day (or an existing task, kind "task").
    matched_record: dict | None = None
    # Index of an earlier item in the same extraction batch that this item
    # duplicates. Set instead of match_id/matched_record for intra-run dupes.
    duplicate_of_new_index: int | None = None


class JudgeResult(BaseModel):
    decisions: list[JudgeDecision] = []


class SimilarTaskMatch(BaseModel):
    """One candidate the judge considers the same task as the new one."""

    task_id: str
    confidence: float = 0.0
    reason: str | None = None


class SimilarTaskJudgement(BaseModel):
    matches: list[SimilarTaskMatch] = []


class TaskAction(BaseModel):
    action: Literal["comment", "complete", "skip", "defer", "schedule"]
    target_task_id: str | None = None
    target_confidence: float = 0.0
    candidate_task_ids: list[str] = []
    body: str | None = None
    skip_reason: str | None = None
    defer_until: date | None = None
    defer_reason: str | None = None
    schedule_date: date | None = None
    schedule_time: time | None = None
