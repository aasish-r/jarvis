"""Surfaces: the views an owner has added to a page of their own (#573).

A *surface* is a named place that holds added views. Home is the first (swipeable
screens, ``surfaces.home``); Health reuses the same shape (``surfaces.health``).
Each surface is a list of screens, each screen an ordered list of entries
``{"view_id": ..., "props": {...}}``. Pure (no DB imports).

Only views that fetch their own data can be added, so the server holds one
allowlist; an id outside it is rejected at the edge (422) rather than stored and
failing to render later.
"""

SURFACE_NAMES = ("home", "health")

#: View ids that carry their own data. ``viewComponents/registry.ts`` marks the
#: same three ``addableToHome``; keep the two lists in step.
SURFACE_VIEW_IDS = ("tasks.whiteboard", "planner.dayCalendar", "fitness.weight_trend")

#: The title the phone's summary card shows for each addable view.
SURFACE_VIEW_TITLES = {
    "tasks.whiteboard": "Whiteboard",
    "planner.dayCalendar": "Day calendar",
    "fitness.weight_trend": "Weight trend",
}


def default_surfaces() -> dict[str, list]:
    return {name: [] for name in SURFACE_NAMES}


def normalize_surfaces(stored: dict | None) -> dict[str, list]:
    """Stored surfaces with every known surface present and empty screens dropped.

    Unknown surface names and entries whose view id left the allowlist are
    ignored on read, so an old row can never break a page.
    """
    result = default_surfaces()
    for name in SURFACE_NAMES:
        screens = (stored or {}).get(name) or []
        cleaned = []
        for screen in screens:
            entries = [
                {"view_id": entry["view_id"], "props": dict(entry.get("props") or {})}
                for entry in screen
                if isinstance(entry, dict) and entry.get("view_id") in SURFACE_VIEW_IDS
            ]
            if entries:
                cleaned.append(entries)
        result[name] = cleaned
    return result
