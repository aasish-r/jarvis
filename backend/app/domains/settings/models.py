import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TimestampMixin
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.methods import DEFAULT_COACH_METHODS
from app.domains.settings.surfaces import default_surfaces


class UserSettings(Base, TimestampMixin):
    __tablename__ = "user_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    push_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    rail_collapsed_by_page: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    show_planner_setup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # "Let Jarvis remember things" (#290). Pausing stops new saves only: stored
    # facts stay visible and are still injected into the Assistant's context.
    memory_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    coach_sources: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=lambda: dict(DEFAULT_COACH_SOURCES)
    )
    # Optional coaching strategies (#184). Core rules are not stored here: they
    # are fixed structure and cannot be switched off.
    coach_methods: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=lambda: dict(DEFAULT_COACH_METHODS)
    )
    # The viewer's Health page arrangement and tip history (#555, ADR-0061):
    # {"profiles": {owner_id: {"pinned": [...], "hidden": [...]}}, "tips": {key: iso}}.
    # Cards are derived on every read and never stored.
    health_page: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    # Days (ISO) the owner answered "Not together" to Money's one-occasion card (#574).
    money_occasion_dismissed: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    # Views the owner added to their own pages (#573): {"home": [[{view_id, props}]],
    # "health": [[...]]}. One list of screens per surface; see ``surfaces.py``.
    surfaces: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=default_surfaces,
        server_default=text('\'{"home": [], "health": []}\''),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
