from pydantic import BaseModel


class ExtractedTask(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: str | None = None
    ai_reasoning: str | None = None


class ExtractedFitness(BaseModel):
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool = False
    body_weight_kg: float | None = None
    notes: str | None = None


class ExtractedNutrition(BaseModel):
    meal_type: str
    description: str
    calories: int | None = None
    water_ml: int | None = None
    is_cheat_meal: bool = False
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


class ExtractionResult(BaseModel):
    tasks: list[ExtractedTask] = []
    physical_fitness: list[ExtractedFitness] = []
    nutrition: list[ExtractedNutrition] = []
    sleep: list[ExtractedSleep] = []
    mental_fitness: list[ExtractedMental] = []
    generic_events: list[ExtractedEvent] = []
    # TODO(phase2): formalize goal_updates shape once goals domain progress schema is finalized.
    goal_updates: list[dict] = []
