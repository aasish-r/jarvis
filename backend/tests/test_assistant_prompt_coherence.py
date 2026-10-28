"""The turn's prose only names tools the turn offers at step one.

ADR-0043 starts every turn with the 18-tool core plus the loop-level
``assistant__search_tools`` meta-tool (``initial_tool_definitions``). Every other
visible Capability is *discoverable*, but it is not *offered*: the model cannot
call it until it spends a step searching. A tool name in model-facing prose — the
system prompt, the discovery paragraph, the meta-tool's description, or a visible
Capability description — is therefore a promise that the call is available now.

The failure this guards against is real and was found by the #303 audit: the
prompt told the model to "prefer calling" ``fitness__log_weight``, to resolve a
meal with ``nutrition__log``, and to reopen a done slot with
``planner__uncomplete_slot`` — all non-core, so each instruction pointed at a tool
missing from step one's ``tools`` array. That is ADR-0041's starvation defect one
layer up: prose promising a call the offered surface does not keep.

Everything named must be in the initial offered set, or be prose that explicitly
tells the model to *search* for it and is allowlisted below. Hidden Capabilities
must never be named at all. Fix the prose rather than widening the allowlist.
"""

import json
import re
from datetime import datetime

from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT, _system_prompt_for
from app.ai.capabilities import build_default_registry
from app.ai.tool_discovery import SEARCH_TOOL_DEFINITION, SEARCH_TOOL_NAME, initial_tool_definitions

# Provider tool names are namespaced with a double underscore (``tasks__list``);
# registry Capability names use a dot (``tasks.list``). Both spellings occur in
# model-facing prose, so both count as naming a tool.
_PROVIDER_NAME_RE = re.compile(r"\b[a-z][a-z0-9]*__[a-z][a-z0-9_]*\b")
_DOTTED_NAME_RE = re.compile(r"\b[a-z][a-z0-9]*\.[a-z][a-z0-9_]*\b")

# English abbreviations that look dotted, not tool names.
_DOTTED_PROSE = {"e.g", "i.e"}

# Non-core names allowed to appear because the sentence around them tells the
# model to search for the tool. Empty on purpose (issue #303): the fix for
# incoherent prose is better prose, not an allowlist entry. Add a name here only
# when its sentence is genuinely a search instruction, never to excuse prose
# pointing at a tool the model cannot call.
SEARCH_GUIDANCE_ALLOWLIST: frozenset[str] = frozenset()


def _registry():
    return build_default_registry()


def _offered_names() -> set[str]:
    """The tool names the model can call on step one: core + the meta-tool."""
    return {definition["function"]["name"] for definition in initial_tool_definitions(_registry())}


def _referenced_names(text: str) -> set[str]:
    """Every tool name (either spelling) the prose names."""
    registry = _registry()
    names = set(_PROVIDER_NAME_RE.findall(text))
    for dotted in _DOTTED_NAME_RE.findall(text):
        if dotted in _DOTTED_PROSE:
            continue
        capability = registry.get(dotted)
        names.add(capability.tool_name if capability is not None else dotted)
    return names


def _model_facing_surface() -> str:
    """All prose the model reads before it may call anything this turn."""
    registry = _registry()
    prompt = _system_prompt_for(datetime(2026, 10, 28, 9, 0))
    descriptions = [
        capability.description for capability in registry.all() if not capability.hidden
    ]
    # Include the definitions the turn actually offers (schemas and their field
    # descriptions) so a cross-reference hiding in a parameter description is
    # caught too, not just the top-level description.
    offered_definitions = json.dumps(initial_tool_definitions(registry))
    return "\n".join(
        [prompt, json.dumps(SEARCH_TOOL_DEFINITION), offered_definitions, *descriptions]
    )


def _unoffered(referenced: set[str]) -> set[str]:
    return referenced - _offered_names() - SEARCH_GUIDANCE_ALLOWLIST


def test_the_turn_prose_only_names_tools_offered_at_step_one():
    referenced = _referenced_names(_model_facing_surface())

    assert referenced, "the prompt/descriptions are expected to name the tools they govern"
    unoffered = _unoffered(referenced)
    assert not unoffered, (
        "model-facing prose names tools the turn does not offer at step one "
        f"(core + {SEARCH_TOOL_NAME}); phrase them as a search instead: "
        f"{sorted(unoffered)}"
    )


def test_hidden_capabilities_are_never_named_in_prose():
    registry = _registry()
    hidden = {
        capability.name: capability.tool_name for capability in registry.all() if capability.hidden
    }
    surface = _model_facing_surface()

    assert _referenced_names(surface) & set(hidden.values()) == set()
    for capability_name in hidden:
        assert capability_name not in surface
    # `view.show` is hidden (ADR-0001): the prompt must describe rendering
    # through the domain tools, not through a tool the model never sees.
    assert "view__show" not in ASSISTANT_SYSTEM_PROMPT
    assert "view.show" not in ASSISTANT_SYSTEM_PROMPT


def test_the_coherence_check_would_catch_a_non_core_name():
    # The check must fail on exactly the defect the audit found: a non-core tool
    # named as if it were callable now.
    registry = _registry()
    nutrition_log = registry.get("nutrition.log")
    assert nutrition_log is not None
    assert not nutrition_log.core

    suspect = "First call nutrition__log to find the meal."

    assert _unoffered(_referenced_names(suspect)) == {"nutrition__log"}


def test_the_search_guidance_allowlist_stays_empty():
    # Allowlisting a name does not make it callable, so it is a last resort, not
    # a fix. The prompt and descriptions must point at the search meta-tool.
    assert not SEARCH_GUIDANCE_ALLOWLIST
