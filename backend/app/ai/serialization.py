"""The undo-protocol seam: one JSON coercion and one snapshot shape.

Every Capability that declares an ``UndoSpec`` captures the prior state of the
rows it touches, and every hidden ``*.restore`` Capability reverses a capture.
Both halves must agree on how a model becomes a JSON-safe payload, so this
module owns the single ``jsonable`` and the single ``snapshot``.
"""

from datetime import date, time
from typing import Any

from sqlalchemy import inspect

# Columns that identify a row or bookkeep it, never part of a restorable state.
_FRAMEWORK_COLUMNS = frozenset({"id", "user_id", "created_at", "updated_at"})


def jsonable(value: Any) -> Any:
    """Coerce a value into something a JSON column or audit log can hold."""
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if isinstance(value, date | time):
        return value.isoformat()
    return value


def snapshot(model: Any, exclude: set[str]) -> dict[str, Any]:
    """Capture a model's restorable columns as a JSON-safe undo payload.

    ``exclude`` names the fields this particular write did not touch;
    framework columns are always dropped. The result is keyed by SQLAlchemy
    attribute name so a restore capability can ``setattr`` it back onto the row.
    """
    excluded = _FRAMEWORK_COLUMNS | exclude
    return {
        column.key: jsonable(getattr(model, column.key))
        for column in inspect(model).mapper.column_attrs
        if column.key not in excluded
    }
