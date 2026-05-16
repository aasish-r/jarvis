from pydantic import BaseModel


class UserProfileResponse(BaseModel):
    user_id: str
    sex_at_birth: str | None
    birth_year: int | None
    height_cm: float | None
    activity_level: str | None
    primary_goal_id: str | None
    weekly_cheat_meals_limit: int
    weekly_cheat_workouts_limit: int
    is_complete: bool

    model_config = {"from_attributes": True}


class UserProfileUpdate(BaseModel):
    sex_at_birth: str | None = None
    birth_year: int | None = None
    height_cm: float | None = None
    activity_level: str | None = None
    primary_goal_id: str | None = None
    weekly_cheat_meals_limit: int | None = None
    weekly_cheat_workouts_limit: int | None = None
