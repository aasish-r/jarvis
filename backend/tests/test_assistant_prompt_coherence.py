"""The system prompt and Capability descriptions only name offered tools.

Every turn now exposes the full visible catalog (ADR-0041), so a name in the
prompt is a promise the model can act on: if the prompt says "prefer the view
tool over `view__show`" but `view.show` is hidden, the model is pointed at a tool
it cannot call. These tests keep the prompt and the capability prose honest —
they may only mention provider tool names the model is actually offered.

The failure this guards against is real: the prompt used to say "Prefer those
over view__show", and a `fitness.weight_trend` description said "do not also
call view.show for it", both referring to a hidden Capability.
"""

import json
import re

from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT
from app.ai.capabilities import build_default_registry

# Provider tool names are namespaced with a double underscore (`tasks__list`);
# nothing else in prompt/description prose uses that shape.
_TOOL_NAME_RE = re.compile(r"\b[a-z][a-z0-9]*__[a-z][a-z0-9_]*\b")


def _visible_tool_names() -> set[str]:
    registry = build_default_registry()
    return {capability.tool_name for capability in registry.all() if not capability.hidden}


def test_prompt_only_references_offered_tools():
    offered = _visible_tool_names()

    referenced = set(_TOOL_NAME_RE.findall(ASSISTANT_SYSTEM_PROMPT))

    assert referenced, "the prompt is expected to name the tools it governs"
    assert referenced <= offered, (
        "ASSISTANT_SYSTEM_PROMPT references tools the model is not offered: "
        f"{sorted(referenced - offered)}"
    )


def test_prompt_does_not_reference_the_hidden_view_capability():
    # `view.show` is hidden (ADR-0001): the prompt must describe rendering
    # through the domain tools, not through a tool the model never sees.
    assert "view__show" not in ASSISTANT_SYSTEM_PROMPT
    assert "view.show" not in ASSISTANT_SYSTEM_PROMPT


def test_tool_descriptions_only_reference_offered_tools():
    registry = build_default_registry()
    offered = {capability.tool_name for capability in registry.all() if not capability.hidden}
    surface = json.dumps(registry.tool_definitions(), ensure_ascii=False)

    referenced = set(_TOOL_NAME_RE.findall(surface))

    assert referenced, "descriptions are expected to cross-reference sibling tools"
    assert referenced <= offered, (
        "tool descriptions reference tools the model is not offered: "
        f"{sorted(referenced - offered)}"
    )
