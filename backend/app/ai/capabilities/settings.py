"""Settings & preferences Capabilities (#30).

Thin wrappers over the settings service, the profile service, and the user's
`preferences` column. Low-risk settings and preferences are a reversible
``write`` that auto-applies; safety-critical or integration settings are
``destructive`` and route through the existing confirmation card before they
run. The split is enforced by which fields each input schema accepts, so an
impactful change cannot travel through the auto-apply path.
"""

import copy
from typing import Any

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
)
from app.core.models import User
from app.domains.profiles import service as profiles_service
from app.domains.settings import service as settings_service

SETTINGS_FIELDS = frozenset(
    {"push_level", "enabled_widgets", "rail_collapsed_by_page", "show_planner_setup"}
)
PROFILE_FIELDS = frozenset(
    {
        "sex_at_birth",
        "birth_year",
        "height_cm",
        "weekly_cheat_meals_limit",
        "weekly_cheat_workouts_limit",
    }
)
USER_FIELDS = frozenset({"name", "timezone", "preferences"})


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) or "none"
    if isinstance(value, dict):
        return ", ".join(f"{key} to {_format_value(item)}" for key, item in value.items()) or "none"
    return str(value)


def _describe_changes(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, value in data.items():
        if key == "replace_preferences":
            continue
        label = key.replace("_", " ")
        if key == "preferences" and isinstance(value, dict):
            parts.extend(
                f"{pref.replace('_', ' ')} to {_format_value(item)}" for pref, item in value.items()
            )
        elif key == "telegram_chat_id":
            parts.append("telegram unlinked" if value is None else f"telegram to {value}")
        else:
            parts.append(f"{label} to {_format_value(value)}")
    if not parts:
        return "No changes."
    return "Set " + ", ".join(parts) + "."


async def _load_user(db, user_id: str) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise ValueError("User not found")
    return user


class ReadSettingsInput(BaseModel):
    """No inputs; reads the caller's current settings and preferences."""


class SettingsProfileSummary(BaseModel):
    sex_at_birth: str | None = None
    birth_year: int | None = None
    height_cm: float | None = None
    weekly_cheat_meals_limit: int
    weekly_cheat_workouts_limit: int
    is_complete: bool


class ReadSettingsOutput(BaseModel):
    push_level: int
    enabled_widgets: list[str]
    show_planner_setup: bool
    allow_destructive_actions: bool
    telegram_linked: bool
    name: str
    timezone: str
    preferences: dict
    profile: SettingsProfileSummary


async def _run_read(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    settings = await settings_service.get_or_create(context.db, context.user_id)
    profile = await profiles_service.ensure_profile(context.db, context.user_id)
    user = await _load_user(context.db, context.user_id)
    output = ReadSettingsOutput(
        push_level=settings.push_level,
        enabled_widgets=list(settings.enabled_widgets or []),
        show_planner_setup=settings.show_planner_setup,
        allow_destructive_actions=settings.allow_destructive_actions,
        telegram_linked=bool(settings.telegram_chat_id),
        name=user.name,
        timezone=user.timezone,
        preferences=dict(user.preferences or {}),
        profile=SettingsProfileSummary(
            sex_at_birth=profile.sex_at_birth,
            birth_year=profile.birth_year,
            height_cm=profile.height_cm,
            weekly_cheat_meals_limit=profile.weekly_cheat_meals_limit,
            weekly_cheat_workouts_limit=profile.weekly_cheat_workouts_limit,
            is_complete=profiles_service.is_complete(profile),
        ),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


read_settings_capability = Capability(
    name="settings.read",
    description=(
        "Read the user's current settings, preferences, and profile details. "
        "Use this whenever the user asks what their settings or preferences are."
    ),
    input_schema=ReadSettingsInput,
    output_schema=ReadSettingsOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run_read,
)


class UpdateSettingsInput(BaseModel):
    push_level: int | None = Field(
        default=None, ge=1, le=5, description="Notification push level 1-5."
    )
    enabled_widgets: list[str] | None = Field(
        default=None, description="Widget ids enabled in the Companion Rail."
    )
    rail_collapsed_by_page: dict | None = Field(
        default=None, description="Per-page collapsed state of the Companion Rail."
    )
    show_planner_setup: bool | None = Field(
        default=None, description="Whether to show the planner setup hint."
    )
    name: str | None = Field(default=None, description="The user's display name.")
    timezone: str | None = Field(
        default=None, description="IANA timezone, for example 'Asia/Kolkata'."
    )
    preferences: dict | None = Field(
        default=None,
        description="Preference keys to merge into the user's existing preferences.",
    )
    sex_at_birth: str | None = Field(default=None, description="'male' or 'female'.")
    birth_year: int | None = Field(default=None, description="Year of birth.")
    height_cm: float | None = Field(default=None, description="Height in centimetres.")
    weekly_cheat_meals_limit: int | None = Field(
        default=None, ge=0, description="Cheat meals allowed per week."
    )
    weekly_cheat_workouts_limit: int | None = Field(
        default=None, ge=0, description="Cheat workouts allowed per week."
    )
    replace_preferences: bool = Field(
        default=False,
        description="Internal: replace the preferences object instead of merging. Leave false.",
    )


class UpdateSettingsOutput(BaseModel):
    summary: str
    changes: dict[str, Any]


async def _run_update(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, UpdateSettingsInput)
    db = context.db
    user_id = context.user_id
    data = params.model_dump(exclude_unset=True)
    replace_preferences = bool(data.pop("replace_preferences", False))

    settings = await settings_service.get_or_create(db, user_id)
    profile = await profiles_service.ensure_profile(db, user_id)
    user = await _load_user(db, user_id)

    settings_updates = {key: value for key, value in data.items() if key in SETTINGS_FIELDS}
    profile_updates = {key: value for key, value in data.items() if key in PROFILE_FIELDS}
    user_updates = {key: value for key, value in data.items() if key in USER_FIELDS}
    preferences_update = user_updates.pop("preferences", None)

    previous: dict[str, Any] = {}
    for key in settings_updates:
        previous[key] = copy.deepcopy(getattr(settings, key))
    for key in profile_updates:
        previous[key] = copy.deepcopy(getattr(profile, key))
    for key in user_updates:
        previous[key] = copy.deepcopy(getattr(user, key))
    if preferences_update is not None:
        previous["preferences"] = copy.deepcopy(dict(user.preferences or {}))
        previous["replace_preferences"] = True

    if settings_updates:
        await settings_service.update_settings(db, settings, settings_updates)
    if profile_updates:
        await profiles_service.update_profile(db, profile, profile_updates)
    for key, value in user_updates.items():
        setattr(user, key, value)
    if preferences_update is not None:
        if replace_preferences:
            user.preferences = dict(preferences_update)
        else:
            user.preferences = {**(user.preferences or {}), **preferences_update}
    await db.flush()

    output = UpdateSettingsOutput(summary=_describe_changes(data), changes=data)
    undo = UndoSpec(capability="settings.update", params=previous) if previous else None
    return CapabilityResult(output=output.model_dump(mode="json"), undo=undo)


update_settings_capability = Capability(
    name="settings.update",
    description=(
        "Update low-risk settings, preferences, and profile details such as the "
        "push level, display name, timezone, widgets, or health inputs. These "
        "changes apply immediately and can be undone."
    ),
    input_schema=UpdateSettingsInput,
    output_schema=UpdateSettingsOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_update,
)


class UpdateImpactfulSettingsInput(BaseModel):
    allow_destructive_actions: bool | None = Field(
        default=None,
        description=(
            "Whether the Assistant is allowed to perform destructive actions at all. "
            "Turning this on lowers the user's safety guardrail."
        ),
    )
    telegram_chat_id: str | None = Field(
        default=None,
        description="Telegram chat id to link the integration to, or null to unlink it.",
    )


class UpdateImpactfulSettingsOutput(BaseModel):
    summary: str
    changes: dict[str, Any]


async def _run_update_impactful(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, UpdateImpactfulSettingsInput)
    data = params.model_dump(exclude_unset=True)
    if not data:
        raise ValueError("No impactful setting was provided.")
    settings = await settings_service.get_or_create(context.db, context.user_id)
    await settings_service.update_settings(context.db, settings, data)
    output = UpdateImpactfulSettingsOutput(summary=_describe_changes(data), changes=data)
    return CapabilityResult(output=output.model_dump(mode="json"))


def _summarize_impactful(params: BaseModel) -> str:
    assert isinstance(params, UpdateImpactfulSettingsInput)
    return _describe_changes(params.model_dump(exclude_unset=True))


update_impactful_settings_capability = Capability(
    name="settings.update_impactful",
    description=(
        "Change an impactful setting that affects safety or connected integrations, "
        "such as allowing destructive actions or linking Telegram. This always "
        "requires the user's confirmation before it is applied."
    ),
    input_schema=UpdateImpactfulSettingsInput,
    output_schema=UpdateImpactfulSettingsOutput,
    permission_scope=PermissionScope.destructive,
    model_tier=ModelTier.fast,
    run=_run_update_impactful,
    summarize=_summarize_impactful,
)
