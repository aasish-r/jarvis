# Core membership lives on the Capability

## Context

[ADR-0043](0043-client-executed-tool-discovery.md) reduced each turn's tool surface to
a small always-on **core** plus the `assistant__search_tools` meta-tool. That decision
said core membership was "a constant in `ai/tool_discovery.py`, pinned by tests": a
hand-maintained `CORE_TOOL_NAMES` tuple listed the names, while
`build_default_registry()` separately listed the same Capabilities (each with `hidden`,
`permission_scope` and the rest of its declaration), and `ASSISTANT_SYSTEM_PROMPT`
promised a third time that "core everyday tools" are already loaded.

So one concept — *this Capability exists and must be loaded on every turn* — was
declared in two code places and restated in prose. Nothing tied them together. A
Capability added to the registry with core intent stayed one edit short of the core
until someone remembered the second list; a renamed core Capability silently shrank the
always-on surface (reported in a warning log, not at request time). The 2026-10-27
learnings incident is the concrete failure mode: "save it as a learning" reached a
surface where the learning tool was not always on, and the model filed a Note in a list
named "Learning". The prompt and tool-surface work had to chase that fix by hand.

The architecture review found this inconsistent with the contract's own premise — the
`CapabilityRegistry` is the single source for the model-facing tool list (ADR-0041) —
and asked for core membership to be part of a Capability's declaration.

## Decision

**`Capability.core: bool = False`.** A Capability now says for itself that it is always
loaded without a discovery step (`backend/app/ai/capabilities/contract.py`). The
docstring points at ADR-0043's addendum. Exactly the 18 Capabilities that are core
today declare `core=True` at their declaration site in `tasks`, `planner`, `notes`,
`learnings`, `memory`, `journal`, `nutrition`, `coaching_board` and `limitations`; no
membership change ships with this ADR.

**The registry derives the tuple.** `ai/tool_discovery.py::core_tool_names(registry)`
returns the names of the Capabilities with `core=True` in registry order, and
`CORE_TOOL_NAMES` is that tuple for `build_default_registry()`, computed at import.
`ToolDiscovery` keeps using it, and keeps reporting a core Capability that is missing
from (or hidden by) the registry it is given, so the existing recovery path and warning
are unchanged. Adding a core Capability is now a one-line change where the Capability
is declared; there is no second list to update and no way for the two to drift.

**ADR-0043 is amended, not replaced.** Its discovery mechanics (the meta-tool, additive
search, the empty-query manifest, `hidden` as the only other exposure switch,
`MAX_TOOL_DEFINITIONS`, token budgets) stand unchanged. Only its sentence fixing core
membership as a constant in `tool_discovery.py` is superseded: membership now lives on
the Capability, and the constant is derived from it. The rationale for *which* names
are core — production action frequencies, the reads included by judgement, the
2026-10-27 learnings incident, ADR-0048's memory tools — stays in ADR-0043 and its
addenda rather than being repeated at nine declaration sites.

**Model-facing order follows registration order.** The initial `tools` array is now
tasks → planner → learnings → memory → notes → assistant → coaching → nutrition →
journal instead of ADR-0043's hand order. This is one prompt-cache miss on deploy; from
then on the order is deterministic and only a deliberate reorder of
`build_default_registry()` (or of a Capability's `core` flag) changes it. The static
part of the prompt and the tool array stay stable across turns, which is the property
the cache needs.

**The prompt prose does not change.** It never names the core list; it says core
everyday tools are already loaded and teaches discovery. The prompt-coherence test
still holds because no new tool name appears in prose.

## Consequences

- **One declaration site.** Adding, renaming, or removing a core Capability is a change
  to that Capability's declaration. The registry list and the always-on list cannot
  diverge.
- **Pinned set unchanged.** `backend/tests/test_tool_discovery.py` still pins the exact
  18 names, and now also asserts that `CORE_TOOL_NAMES` equals the registry-derived
  tuple, that every listed Capability declares `core=True` and is not hidden, and that
  `tests/test_capabilities.py` sees the flag default to `False` on ordinary
  Capabilities. A retune of the core must still be a deliberate, reviewed change.
- **One prompt-cache miss, then stable.** The reordered array costs one cache rebuild at
  deploy. The core + meta-tool token budget is unchanged (~5.1k against the 6k test
  limit); the empty-query manifest and search payloads are unaffected.
- **No new import cycle.** `tool_discovery` now imports `app.ai.capabilities` to derive
  the constant at import. Capability modules do not import the loop, so the dependency
  stays one-way; the capabilities package already builds the registry at import for its
  View Component guard.
- **Not changed:** the 18 core names, their order relative to each other only through
  registry order, the prompt, `hidden`, discovery additivity, the total tool cap, and
  the "a visible tool named without a search still executes" guarantee. ADR-0043's
  production eval follow-up (retune the core from real usage) still applies.

## Status

Accepted 2026-10-27. Amends [ADR-0043](0043-client-executed-tool-discovery.md)'s core
membership mechanism; supersedes only its "constant in `ai/tool_discovery.py`" sentence.
