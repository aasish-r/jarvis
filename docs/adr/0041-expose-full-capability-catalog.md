# Expose the full Capability catalog on every turn

## Context

`CapabilityRouter` narrowed each Conversation turn to the Capability namespaces its keyword match
selected, with an all-or-nothing fallback to the full catalog only when **no** namespace matched.
On 2026-10-26 a production turn (conversation `85b04c3e-…`, 17:24 IST) arrived as a plain bug
report: "Messages sent to jarvis in mobile not responding - This was an issue and I fixed it today".
The message's only routing token was `today`, which matched the `planner` namespace, so the turn
exposed 10 tools. `tasks.create` and `tasks.complete` were not among them, and the Assistant
truthfully told the user it could not create a task. The follow-up message contained `tasks`; the
same conversation then exposed 43 tools including the whole `tasks` namespace. No error or warning
was logged: the turn succeeded, with the wrong tools. The router had no logger at all — only the
tool count was visible in the logs (10 vs 43), which is how the incident was found.

This is the same bug class as #244. Task capture already starved once: schedule language such as
"I want to work out every day" matched the `mental`/`planner` vocabularies rather than `tasks`, so
the model never saw `tasks.create`. The fix then was to add words to the curated
`NAMESPACE_ROUTING_KEYWORDS` table. That patched one sentence shape; it did not change the fact
that the router guesses intent from a lexical token set. Any single accidental match also disables
the full-catalog fallback, because "one namespace matched" is indistinguishable from "the match is
right" — so a false positive silently hides every tool the turn actually needed. Every vocabulary
addition only moves the boundary where the next starvation happens, and a Capability name or
description change can move it again.

## Decision

1. **Delete per-turn keyword routing.** `capabilities/routing.py` and
   `capabilities/routing_keywords.py` are deleted along with the routing metadata they projected
   onto Capabilities: `namespace`, `route_tokens` and `always_available`, plus the now-unused
   `CapabilityRegistry.in_namespace()`. The Assistant no longer filters a turn's tools.
2. **Every turn exposes the full visible catalog.** `stream_turn` passes
   `CapabilityRegistry.tool_definitions()` — every registered Capability that is not `hidden` — to
   the model, at every step of the turn.
3. **`hidden` stays the only exposure switch.** It keeps undo/restore adapters (and `view.show`)
   off the model's tool list while leaving them resolvable by the registry for undo and view
   actions. Hiding is the only reason a Capability is not exposed.
4. **No replacement router ships with this change.** Tool selection, if it is needed at all, is a
   separate decision with its own evidence (see follow-ups).

## Rejected alternatives

- **Fail-open keyword routing** (narrow only when the match is "confident", fall back otherwise).
  The production message had exactly one strong-looking token and one namespace; no confidence
  heuristic could tell that match apart from a correct one. It is the same silent failure mode with
  more code and the same vocabulary maintenance.
- **Model-driven tool discovery / search.** A second model step to choose tools across turns adds
  latency and cost on every request and introduces a new failure mode; the model already chooses
  among the tools it is offered. Revisit only if the full catalog measurably hurts selection
  quality.
- **Tell the model its tools are a filtered subset.** The system prompt could have explained the
  starvation ("you may not have every tool this turn"), but it cannot create the missing tool. It
  would also require the router to stay, and the router is the defect.
- **Keep the router but log and monitor its decisions.** Logging would have made this incident
  visible sooner; it would not have prevented the turn from having the wrong tools. A known-silent
  failure mode that is merely observed is still a failure mode.
- **One generic dispatch tool instead of ~67 definitions.** That is a different agent design, not a
  fix for starvation, and it still needs honest exposure of what exists.

## Consequences

- **Cost per turn goes up.** Today the visible catalog is 67 tools — about 76 KB of JSON, roughly
  19k input tokens — sent on every model step of every turn. Prompt caching (where the provider
  supports it) is what keeps this affordable; the context budget and per-turn latency need to be
  measured in production. **Follow-up:** measure per-turn token usage and latency, and decide
  whether tool selection, description pruning or a context budget needs its own ADR.
- **Silent starvation is structurally impossible.** A turn's tool list no longer depends on how the
  user's message happens to be worded, so a Capability cannot be hidden by an accidental keyword
  match.
- **The failure class from #244 cannot recur.** A new Capability is exposed on every turn by
  default; there is no namespace table to keep in sync and no vocabulary to maintain.
- **Routing decisions no longer exist**, so they cannot be (and need not be) logged. Tool calls the
  model actually makes are still audited (`ai/audit.py`) and the offered tool count remains logged.
- **`hidden` becomes load-bearing.** A Capability intended only for undo/restore/view actions must
  declare `hidden=True`; otherwise it is exposed to the model every turn.
- **Tests.** `backend/tests/test_assistant_tool_exposure.py` drives `stream_turn` with a scripted
  model and pins: every step receives exactly the registry's visible catalog, hidden Capabilities
  are never offered, and the exact production message is offered `tasks.create` and
  `tasks.complete`.
- **Supersedes routing metadata only.** [ADR-0012](0012-registries-from-capability-metadata.md)'s
  registry-derived view identity and duplicate-name guard stand; its namespace/`route_tokens`
  projection is superseded here.

## Status

Accepted 2026-10-26. Implemented by deleting `routing.py`/`routing_keywords.py` and the routing
Capability metadata, and exposing `CapabilityRegistry.tool_definitions()` in `stream_turn`;
[ADR-0012](0012-registries-from-capability-metadata.md) is amended accordingly. The production
evidence is the 2026-10-26 conversation above and its 10-tool vs 43-tool log lines. Follow-up:
tool-selection quality and context cost over the full catalog.
