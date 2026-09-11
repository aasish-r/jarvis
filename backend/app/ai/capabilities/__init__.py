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
from app.ai.capabilities.goals import (
    create_goal_capability,
    delete_goal_capability,
    list_goals_capability,
    update_goal_capability,
)
from app.ai.capabilities.guidelines import (
    archive_guideline_capability,
    create_guideline_capability,
    list_guidelines_capability,
    update_guideline_capability,
)
from app.ai.capabilities.limitations import report_limitation_capability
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
            list_goals_capability,
            create_goal_capability,
            update_goal_capability,
            delete_goal_capability,
            list_guidelines_capability,
            create_guideline_capability,
            update_guideline_capability,
            archive_guideline_capability,
            show_view_capability,
            report_limitation_capability,
        ]
    )


def get_capability_registry() -> CapabilityRegistry:
    """FastAPI dependency: the Capability registry used for Conversation turns."""
    return build_default_registry()
