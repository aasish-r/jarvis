"""Register the default widgets once, mirroring the frontend registry index."""

from app.widgets import (
    body_today,
    momentum,
    open_goals,
    open_loops,
    patterns,
    streak,
    task_backlog_peek,
    task_patterns,
    week_question,
    wellbeing_today,
    yesterday,
)
from app.widgets.registry import WidgetDef, register_widget, registered_widgets

_DEFAULT_WIDGETS = (
    WidgetDef("yesterday", yesterday.fetch),
    WidgetDef("open_loops", open_loops.fetch),
    WidgetDef("patterns", patterns.fetch),
    WidgetDef("body_today", body_today.fetch),
    WidgetDef("open_goals", open_goals.fetch),
    WidgetDef("momentum", momentum.fetch),
    WidgetDef("streak", streak.fetch),
    WidgetDef("week_question", week_question.fetch),
    WidgetDef("task_backlog_peek", task_backlog_peek.fetch),
    WidgetDef("task_patterns", task_patterns.fetch),
    WidgetDef("wellbeing_today", wellbeing_today.fetch),
)

for _widget in _DEFAULT_WIDGETS:
    register_widget(_widget)

__all__ = ["registered_widgets"]
