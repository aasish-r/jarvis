"""A regression guard on what a turn pays for the tool surface.

Since ADR-0043 (client-executed discovery) a turn does not send the whole
visible Capability catalog. What it pays is:

(a) the pinned core set — the Capabilities declared ``core=True`` (ADR-0049)
    plus the ``assistant__search_tools`` meta-tool — sent on every step;
(b) whatever it loads by search, bounded here per domain by an allowance;
(c) at most ``MAX_TOOL_DEFINITIONS`` (40) definitions per turn (ADR-0043),
    which stays pinned below.

A whole-catalog ceiling no longer measures any turn's cost; it only constrained
authoring, so it is retired (ADR-0042 addendum #12, issue #529). Its history
(``BUDGET_CHARS`` 52,969 -> 76,079, addenda 1-11) lives in ADR-0042 and git
history.

Budgets are explicit constants, each with a recorded reason. A change that
pushes a budget is not forbidden, but it must be deliberate: trim, or raise the
constant with a dated comment saying why and an ADR-0042 note.
"""

import dataclasses
import json
from collections import defaultdict

from app.ai import tool_discovery
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import Capability, CapabilityRegistry
from app.ai.tool_discovery import SEARCH_TOOL_DEFINITION

# Core is what every step of every turn pays, so it gets the tightest guard.
# Measured 2026-11-19: 19,017 chars (18 core Capabilities + the meta-tool),
# ~230 chars of headroom (the same ~250 convention the old whole-catalog budget
# used).
# Raised 2026-12-01 (#552 T2) to 20,400: memory__search is core (a Looked up memory
# is found only by searching it, so the model must always be offered it) and
# memory__remember gained domain, kind and quote. Measured 20,133 (19 core
# Capabilities + the meta-tool), ~250 headroom (ADR-0060).
# Raised 2026-12-16 to 21,400 (ADR-0064): planner__finish_focus now also records
# finished focus from a length or times (the retired, search-only
# create_focus_session reached 4 of 20 production "I did N minutes" asks; the
# rest went to create_slot, start_focus or nowhere), and planner__start_focus
# gained started_at/title/life_area ("Start a work focus session" could not be
# tagged work). Measured 21,153, ~250 headroom. Core count unchanged (18).
CORE_BUDGET_CHARS = 21_400

# Chars of non-core visible tool definitions one domain (the namespace before
# the first ".") may add when a turn loads it. Default rule: the measured value
# rounded up to the next 100, plus 200 (so 200-299 chars of headroom). Measured
# 2026-11-19.
#
# Finance is the exception. Measured 4,774 (5 tools, after #522) + room for the Bill write
# tool (#519: one tool, ~6 params, ~1,200 chars; compare set_task_cost at 576
# with few params and log_expense at 1,332 with 13) + value-link fields on
# finance.update_expense (#520: value_from, value_amount, value_kind — ~3
# optional properties at ~130 chars each plus a short description clause,
# ~450) = 6,424, plus the standard ~250 headroom = 6,700. That lets #519/#520
# land without trimming existing Money descriptions further; whoever lands them
# re-measures and records the new number here.
# #519 landed 2026-11-19: finance.set_bill measures 1,202 chars (8 optional params) and
# #517 grew finance.summary, so Finance measures 6,392 (6 tools): only 308 under 6,700,
# less than #520's ~450. Raised to 7,100 = 6,392 + ~450 (#520) + ~250 headroom
# (ADR-0042 addendum #12 note).
# #520 landed 2026-11-19: value_from/value_amount/value_kind on finance.update_expense and
# benefit_percent/benefit_payee on finance.set_bill measure 7,014 (6 tools), ~640 over #519,
# above the ~450 earmark. Raised to 7,300 = 7,014 + ~250 headroom (ADR-0042 #12 note).
# #521 landed 2026-11-19: the one visible addition is finance.set_bill's `renewal_prompt`
# parameter (an on/never enum with a short description); the renewal answers ride hidden
# capabilities (finance.answer_renewal, finance.restore_renewal) and the Pane's answer action.
# Finance measures 7,164 (6 tools), +150. Raised to 7,400 = 7,164 + ~250 headroom (ADR-0042 #12 note).
# #542 landed 2026-11-23: the "paid for someone / gift / family / who was it for" rules ride the
# finance tool descriptions (the model reads them at the moment of choice; the system prompt holds
# no money guidance). After trimming the wording, Finance measures 7,624 (6 tools), +373 over
# 7,251 on main. Raised to 7,900 = 7,624 + ~250 headroom (ADR-0042 #12 note).
# #558 landed 2026-12-04: finance.set_salary (one `amount` param, 386 chars) lets the owner
# correct the salary "after salary" learns; card bills ride finance.summary. Finance measures
# 8,068 (7 tools). Raised to 8,300 = 8,068 + ~250 headroom (ADR-0042 #12 note).
# #563 landed 2026-12-04: finance.rename_account (`account` + `name`, ~490 chars) renames a card
# in words ("call ••6148 my Millennia card"); its undo is hidden. Finance measures 8,557 (8 tools).
# Raised to 8,800 = 8,557 + ~250 headroom (ADR-0042 #12 note).
# #574 landed 2026-12-14: finance.annotate_transactions (tag, head or comment on many rows from a
# description; replaces the Money page's bulk selection; its undo is hidden) measures 1,255 chars.
# Finance measures 9,812 (9 tools). Raised to 10,100 = 9,812 + ~250 headroom (ADR-0042 #12 note).
DOMAIN_ALLOWANCE_CHARS: dict[str, int] = {
    "tasks": 16_100,  # 14 tools, 15,832 measured
    "planner": 5_200,  # 4 tools, 4,950 measured
    "finance": 10_100,  # 9 tools, 9,812 measured (after #574); see the arithmetic above
    "suggestions": 4_300,  # 4 tools, 4,038 measured
    "notes": 4_300,  # 9 tools, 4,012 measured
    "goals": 3_400,  # 4 tools, 3,114 measured
    "fitness": 3_000,  # 5 tools, 2,755 measured
    "nutrition": 2_800,  # 4 tools, 2,566 measured
    "coaching": 2_600,  # 4 tools, 2,350 measured
    "settings": 2_500,  # 2 tools, 2,236 measured
    "sleep": 1_800,  # 3 tools, 1,545 measured
    # Raised 2026-12-01 (#552 T2): memory__update takes domain and kind; measured 1,849.
    "memory": 2_100,
    "reflections": 1_700,  # 3 tools, 1,471 measured
    # Raised 2026-12-13 (#575, ADR-0042 note): journal.settle_note (note id, accept/dismiss, choice,
    # changes; 635 chars) lets the owner settle a margin note from the rail. 3 tools, 1,846 measured.
    "journal": 2_100,
    "progress": 900,  # 1 tool, 625 measured
    # Raised 2026-12-02 (#555 T10, ADR-0062): health.log_episode measures 821, so +900.
    "health": 1_500,  # 2 tools, 1,127 measured
    # Added 2026-12-04 (#557 T10, ADR-0042 note): focus.week, one read, 437 measured (500 rounded up + 200 headroom).
    "focus": 700,
}

_FIX = "trim, or raise the constant with a dated comment and an ADR-0042 note"


def _chars(capabilities: list[Capability], *extra: dict) -> int:
    definitions = [c.tool_definition() for c in capabilities] + list(extra)
    return len(json.dumps(definitions, ensure_ascii=False))


def surface_overruns(registry: CapabilityRegistry) -> list[str]:
    """Human-readable violations of the per-turn tool-surface budgets."""
    visible = [c for c in registry.all() if not c.hidden]
    messages: list[str] = []

    core = [c for c in visible if c.core]
    core_chars = _chars(core, SEARCH_TOOL_DEFINITION)
    if core_chars > CORE_BUDGET_CHARS:
        messages.append(
            f"core set (every step of every turn) is {core_chars} chars, over the "
            f"{CORE_BUDGET_CHARS}-char CORE_BUDGET_CHARS; {_FIX}"
        )

    by_domain: dict[str, list[Capability]] = defaultdict(list)
    for capability in visible:
        if not capability.core:
            by_domain[capability.name.split(".", 1)[0]].append(capability)

    for domain, capabilities in sorted(by_domain.items()):
        measured = _chars(capabilities)
        allowance = DOMAIN_ALLOWANCE_CHARS.get(domain)
        if allowance is None:
            messages.append(
                f"domain {domain!r} has {len(capabilities)} discoverable tools "
                f"({measured} chars) but no DOMAIN_ALLOWANCE_CHARS entry; add an "
                "allowance with a recorded reason"
            )
        elif measured > allowance:
            messages.append(
                f"domain {domain!r} is {measured} chars, over its {allowance}-char "
                f"allowance; {_FIX}"
            )

    for domain in sorted(set(DOMAIN_ALLOWANCE_CHARS) - set(by_domain)):
        messages.append(
            f"allowance for domain {domain!r} is stale: it has no discoverable "
            "tools; remove it from DOMAIN_ALLOWANCE_CHARS"
        )
    return messages


def _only(messages: list[str], needle: str) -> list[str]:
    return [m for m in messages if needle in m]


def test_core_set_stays_inside_its_char_budget():
    overruns = _only(surface_overruns(build_default_registry()), "core set")
    assert not overruns, "\n".join(overruns)


def test_each_discoverable_domain_stays_inside_its_allowance():
    overruns = _only(surface_overruns(build_default_registry()), "over its")
    assert not overruns, "\n".join(overruns)


def test_every_discoverable_domain_has_an_allowance_and_none_is_stale():
    messages = surface_overruns(build_default_registry())
    bad = _only(messages, "no DOMAIN_ALLOWANCE_CHARS entry") + _only(messages, "is stale")
    assert not bad, "\n".join(bad)


def test_per_turn_definition_cap_is_pinned_at_forty():
    assert tool_discovery.MAX_TOOL_DEFINITIONS == 40, (
        "MAX_TOOL_DEFINITIONS is pinned by ADR-0043; changing the per-turn cap "
        "needs measured evidence recorded in that ADR's addendum"
    )
    core = [c for c in build_default_registry().all() if not c.hidden and c.core]
    assert len(core) + 1 < tool_discovery.MAX_TOOL_DEFINITIONS, (
        "core + the meta-tool must leave room for tools loaded by search"
    )


def test_a_deliberate_overflow_is_reported():
    base = build_default_registry().all()
    assert surface_overruns(CapabilityRegistry(base)) == []

    pad = "x" * 8_000
    finance = next(c for c in base if c.name.startswith("finance.") and not c.hidden and not c.core)
    core = next(c for c in base if c.core and not c.hidden)
    template = next(c for c in base if not c.hidden and not c.core)
    extra = dataclasses.replace(template, name="zzzdomain.extra", description="An extra tool.")

    inflated = [
        dataclasses.replace(c, description=c.description + pad) if c in (finance, core) else c
        for c in base
    ]
    messages = surface_overruns(CapabilityRegistry([*inflated, extra]))

    assert any("core set" in m and str(CORE_BUDGET_CHARS) in m for m in messages), messages
    assert any("'finance'" in m and "over its" in m for m in messages), messages
    assert any("'zzzdomain'" in m and "no DOMAIN_ALLOWANCE_CHARS" in m for m in messages), messages


def test_a_stale_allowance_is_reported():
    base = [c for c in build_default_registry().all() if not c.name.startswith("health.")]
    messages = surface_overruns(CapabilityRegistry(base))
    assert any("'health'" in m and "stale" in m for m in messages), messages


def test_tool_schemas_keep_a_property_named_title_but_drop_its_annotation():
    """A real `title` argument survives; pydantic's human-facing titles do not.

    Regression for the pre-fix stripper: it deleted the *property* named `title`
    at every nesting level too, so `tasks.create` required a field its schema no
    longer described (ADR-0042 addendum #2).
    """
    tool = build_default_registry().get("tasks.create").tool_definition()
    parameters = tool["function"]["parameters"]

    assert "title" in parameters["properties"]
    assert "title" in parameters["required"]
    assert parameters["properties"]["title"]["description"] == "Short task title."

    # The noise trim still works: no annotation key named `title` with a string
    # value anywhere in the serialized surface (only property names remain).
    serialized = json.dumps(build_default_registry().tool_definitions(), ensure_ascii=False)
    assert '"title": "' not in serialized
