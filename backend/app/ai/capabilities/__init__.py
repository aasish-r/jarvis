"""The Capability registry the Assistant resolves tools from."""

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityRegistry,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
    ViewReference,
)
from app.ai.capabilities.fitness import (
    delete_fitness_log_capability,
    log_workout_capability,
    weight_trend_capability,
)
from app.ai.capabilities.limitations import report_limitation_capability
from app.ai.capabilities.mental import (
    delete_mental_log_capability,
    log_mental_session_capability,
    mood_capability,
)
from app.ai.capabilities.nutrition import (
    delete_nutrition_log_capability,
    log_meal_capability,
    nutrition_log_capability,
)
from app.ai.capabilities.sleep import (
    delete_sleep_log_capability,
    log_sleep_capability,
    sleep_summary_capability,
)
from app.ai.capabilities.tasks import (
    create_task_capability,
    delete_task_capability,
    list_tasks_capability,
)
from app.ai.capabilities.views import VIEW_COMPONENTS, show_view_capability

__all__ = [
    "VIEW_COMPONENTS",
    "Capability",
    "CapabilityContext",
    "CapabilityRegistry",
    "CapabilityResult",
    "ModelTier",
    "PermissionScope",
    "UndoSpec",
    "ViewReference",
    "build_default_registry",
    "get_capability_registry",
]


def build_default_registry() -> CapabilityRegistry:
    """A fresh registry with the product's Capabilities registered."""
    return CapabilityRegistry(
        [
            list_tasks_capability,
            create_task_capability,
            delete_task_capability,
            show_view_capability,
            report_limitation_capability,
            log_workout_capability,
            weight_trend_capability,
            delete_fitness_log_capability,
            log_meal_capability,
            nutrition_log_capability,
            delete_nutrition_log_capability,
            log_sleep_capability,
            sleep_summary_capability,
            delete_sleep_log_capability,
            log_mental_session_capability,
            mood_capability,
            delete_mental_log_capability,
        ]
    )


def get_capability_registry() -> CapabilityRegistry:
    """FastAPI dependency: the Capability registry used for Conversation turns."""
    return build_default_registry()
