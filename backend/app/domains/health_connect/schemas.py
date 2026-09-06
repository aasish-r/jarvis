from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator


class PeriodImport(BaseModel):
    source_id: str = Field(min_length=1, max_length=255)
    start_date: date
    end_date: date | None = None
    source_label: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("period end_date must not be before start_date")
        return self


class WorkoutImport(BaseModel):
    source_id: str = Field(min_length=1, max_length=255)
    date: date
    start_time: datetime
    end_time: datetime
    workout_type: str = Field(min_length=1, max_length=50)
    calories_burned: float | None = Field(default=None, ge=0, le=10000)
    source_label: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("workout end_time must be after start_time")
        if self.start_time.date() != self.date:
            raise ValueError("workout start_time must match date")
        return self


class DailyActivityImport(BaseModel):
    date: date
    steps: int = Field(ge=0, le=200000)
    active_calories_burned: float | None = Field(default=None, ge=0, le=20000)
    source_label: str | None = Field(default=None, max_length=255)


class HealthConnectSyncRequest(BaseModel):
    cursor: str = Field(min_length=1, max_length=255)
    periods: list[PeriodImport] = Field(default_factory=list)
    workouts: list[WorkoutImport] = Field(default_factory=list)
    daily_activity: list[DailyActivityImport] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_source_ids(self):
        if len({row.source_id for row in self.periods}) != len(self.periods):
            raise ValueError("duplicate period source_id")
        if len({row.source_id for row in self.workouts}) != len(self.workouts):
            raise ValueError("duplicate workout source_id")
        if len({row.date for row in self.daily_activity}) != len(self.daily_activity):
            raise ValueError("duplicate daily activity date")
        return self
