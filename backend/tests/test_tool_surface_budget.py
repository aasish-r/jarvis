"""A regression guard on the size of the per-step tool surface.

Every model step of every turn sends the whole visible Capability catalog as
function definitions (ADR-0041), and a turn may take up to five steps, so a
verbose description or schema is paid for many times per conversation. On
2026-10-26 the catalog serialized to 76,079 chars (~20.6k tokens) per step; the
surface-hardening pass (ADR-0042) cut it to 52,969 chars (~14.3k tokens) — a
30.4% reduction — by trimming prose and dropping pydantic's human-facing schema
documentation.

This test pins that win. A change that pushes the surface past the budget is not
forbidden, but it must be deliberate: trim elsewhere, or raise ``BUDGET_CHARS``
(and record why in the relevant ADR). +3% headroom leaves room for a small copy
edit without shipping a silent regression.
"""

import json

from app.ai.capabilities import build_default_registry

# Measured 2026-10-26 on branch refactor/tool-surface-hardening: 52,969 chars.
# +3% headroom ≈ 54,558, rounded to the number below.
BUDGET_CHARS = 54_600

# The pre-hardening surface this budget must stay clearly below (ADR-0042).
PRE_HARDENING_CHARS = 76_079


def _serialized_surface() -> str:
    registry = build_default_registry()
    return json.dumps(registry.tool_definitions(), ensure_ascii=False)


def test_tool_surface_stays_inside_its_char_budget():
    serialized = _serialized_surface()

    assert len(serialized) <= BUDGET_CHARS, (
        f"the visible tool surface is {len(serialized)} chars, over the "
        f"{BUDGET_CHARS}-char budget (+3% above the 52,969 measured after "
        "ADR-0042). Trim descriptions/schema prose or raise the budget with a "
        "recorded reason."
    )


def test_tool_surface_keeps_its_hardening_win():
    # At least the 30% reduction ADR-0042 promised; a budget bump must not
    # quietly give the win back.
    serialized = _serialized_surface()

    assert len(serialized) <= PRE_HARDENING_CHARS * 0.70, (
        f"the visible tool surface is {len(serialized)} chars, which is less "
        "than the 30% reduction ADR-0042 committed to"
    )
