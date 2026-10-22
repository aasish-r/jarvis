"""The undo-protocol seam: one JSON coercion, one snapshot shape, one generator.

Every Capability that declares an ``UndoSpec`` captures the prior state of the
rows it touches, and every hidden ``*.restore`` Capability reverses a capture.
Both halves must agree on how a model becomes a JSON-safe payload, so this
module owns the single ``jsonable``, the single ``snapshot`` (plus its
``snapshot_touched`` positive form), and the generator that derives a restore
capability's input model from a row's own columns.
"""

from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel, create_model
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Time,
    inspect,
)

# Columns that identify a row or bookkeep it, never part of a restorable state.
_FRAMEWORK_COLUMNS = frozenset({"id", "user_id", "created_at", "updated_at"})

# SQLAlchemy column type -> the Python type its restore field validates as.
_COLUMN_TYPES: tuple[tuple[type, type], ...] = (
    (Boolean, bool),
    (Integer, int),
    (Float, float),
    (DateTime, datetime),
    (Date, date),
    (Time, time),
    (String, str),
)


def jsonable(value: Any) -> Any:
    """Coerce a value into something a JSON column or audit log can hold."""
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if isinstance(value, date | time):
        return value.isoformat()
    return value


def snapshot(model: Any, exclude: set[str] | frozenset[str]) -> dict[str, Any]:
    """Capture a model's restorable columns as a JSON-safe undo payload.

    ``exclude`` names the fields this particular write did not touch;
    framework columns are always dropped. The result is keyed by SQLAlchemy
    attribute name so a restore capability can ``setattr`` it back onto the row.
    """
    return {
        column.key: jsonable(getattr(model, column.key))
        for column in inspect(model).mapper.column_attrs
        if column.key not in _FRAMEWORK_COLUMNS | exclude
    }


def snapshot_touched(model: Any, touched: set[str] | frozenset[str]) -> dict[str, Any]:
    """Capture only the restorable columns named in ``touched``.

    The positive counterpart to ``snapshot``: a write names the columns it set
    instead of inverting a "never restorable" set, so a caller cannot silently
    drop a column it forgot to list. Framework columns are never captured.
    """
    return {
        column.key: jsonable(getattr(model, column.key))
        for column in inspect(model).mapper.column_attrs
        if column.key in touched and column.key not in _FRAMEWORK_COLUMNS
    }


def restorable_fields(
    model: Any, exclude: set[str] | frozenset[str] = frozenset()
) -> tuple[str, ...]:
    """The model's columns a hidden restore may set back onto a row."""
    excluded = _FRAMEWORK_COLUMNS | set(exclude)
    return tuple(
        column.key for column in inspect(model).mapper.column_attrs if column.key not in excluded
    )


def _column_type(column: Any) -> type:
    for sa_type, python_type in _COLUMN_TYPES:
        if isinstance(column.type, sa_type):
            return python_type
    return str


def restore_input_model(
    model: Any,
    *,
    id_field: str,
    name: str,
    exclude: set[str] | frozenset[str] = frozenset(),
    extra_fields: dict[str, tuple[Any, Any]] | None = None,
) -> type[BaseModel]:
    """Build a hidden ``*.restore`` Capability's input model from a row model.

    Each restorable column becomes an optional field, so a snapshot may carry
    only the fields its write touched; ``id_field`` names the row to reload and
    ``extra_fields`` carries non-column state a restore needs.
    """
    excluded = _FRAMEWORK_COLUMNS | set(exclude)
    fields: dict[str, Any] = {id_field: (str, ...)}
    for column in inspect(model).mapper.column_attrs:
        if column.key not in excluded:
            fields[column.key] = (_column_type(column.columns[0]) | None, None)
    if extra_fields:
        fields.update(extra_fields)
    return create_model(name, **fields)
