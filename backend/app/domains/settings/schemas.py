from pydantic import BaseModel, Field, model_validator


class UserSettingsResponse(BaseModel):
    id: str
    push_level: int
    enabled_widgets: list[str]
    rail_collapsed_by_page: dict
    telegram_chat_id: str | None = None
    telegram_linked: bool = False

    @model_validator(mode="before")
    @classmethod
    def compute_telegram_linked(cls, data):
        if hasattr(data, "telegram_chat_id"):
            obj = data
            chat_id = obj.telegram_chat_id
        else:
            chat_id = data.get("telegram_chat_id")
        if isinstance(data, dict):
            data["telegram_linked"] = bool(chat_id)
        return data

    model_config = {"from_attributes": True}


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
    telegram_chat_id: str | None = None
