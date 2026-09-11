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
from app.ai.capabilities.limitations import report_limitation_capability
from app.ai.capabilities.settings import (
    read_settings_capability,
    update_impactful_settings_capability,
    update_settings_capability,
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
            read_settings_capability,
            update_settings_capability,
            update_impactful_settings_capability,
            show_view_capability,
            report_limitation_capability,
        ]
    )


def get_capability_registry() -> CapabilityRegistry:
    """FastAPI dependency: the Capability registry used for Conversation turns."""
    return build_default_registry()
