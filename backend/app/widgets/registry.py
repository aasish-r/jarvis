"""The backend Widget registry (ADR-0016).

A widget is a read-only aggregation the Companion Rail requests by id. The
router reads this one registry to mount its routes, so a widget's module and its
HTTP path are declared in one registration rather than in the module plus a
hand-maintained route list. Mirrors the frontend ``VIEW_COMPONENTS`` registry.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

WidgetFetcher = Callable[[AsyncSession, str], Awaitable[dict]]


@dataclass(frozen=True)
class WidgetDef:
    id: str
    fetch: WidgetFetcher

    @property
    def path(self) -> str:
        """The URL segment for this widget; ids use underscores, paths hyphens."""
        return self.id.replace("_", "-")


_registry: dict[str, WidgetDef] = {}


def register_widget(widget: WidgetDef) -> None:
    if widget.id in _registry:
        raise ValueError(f"duplicate widget id: {widget.id}")
    _registry[widget.id] = widget


def get_widget(widget_id: str) -> WidgetDef | None:
    return _registry.get(widget_id)


def registered_widgets() -> list[WidgetDef]:
    return list(_registry.values())
