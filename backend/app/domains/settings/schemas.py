from pydantic import BaseModel, Field, model_validator


class UserSettingsResponse(BaseModel):
    id: str
    push_level: int
    enabled_widgets: list[str]
    rail_collapsed_by_page: dict
    show_planner_setup: bool = True
    allow_destructive_actions: bool = False
    telegram_chat_id: str | None = None
    telegram_linked: bool = False

    @model_validator(mode="after")
    def compute_telegram_linked(self):
        self.telegram_linked = bool(self.telegram_chat_id)
        return self

    model_config = {"from_attributes": True}


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
    show_planner_setup: bool | None = None
    allow_destructive_actions: bool | None = None
    telegram_chat_id: str | None = None
