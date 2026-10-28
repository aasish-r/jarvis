# Client-executed tool discovery: a small core plus a searchable catalog

## Context

[ADR-0041](0041-expose-full-capability-catalog.md) deleted per-turn keyword routing and exposed
the full visible Capability catalog on every model step. That fixed the silent starvation of the
2026-10-26 production turn, but it costs: 67 tool definitions — about 76 KB of JSON, **~20.6k input
tokens** — are re-sent at every step of every turn, even a one-line "thanks". The ADR itself left
"tool selection, description pruning or a context budget" as a follow-up.

The available alternatives do not fit:

- **Keyword routing is not revisited.** It was the defect: a lexical guess silently hid the tools a
  turn needed, and no confidence heuristic could tell a correct match from an accidental one.
- **Provider-native deferred loading is unavailable.** LiteLLM's tool-search / deferred-tool support
  is Anthropic-family only (server-side `tool_search_tool`); DeepSeek — the production model —
  exposes plain function calling. A provider-side mechanism also cannot feed our trust spine or
  audit trail. Any solution must live in the hand-rolled loop (ADR-0003).

Recommendation #3 from the full-catalog review was **client-executed tool discovery**: a small
always-on core plus a searchable catalog, model-driven, additive and recoverable. This ADR records
that design.

## Decision

1. **A turn starts with a 15-tool core plus one synthetic meta-tool.** `stream_turn` no longer sends
   `CapabilityRegistry.tool_definitions()`. Every step of a turn starts with these 16 definitions
   (~6.0k tokens total, down from ~20.6k for 67):

   | Core tool | Why it is always on |
   | --- | --- |
   | `tasks.create` (production writes 72) | capture is the highest-volume action |
   | `tasks.complete` (5), `tasks.bulk_complete` (7) | closing work |
   | `planner.start_focus` (17), `planner.finish_focus` (11) | focus flow |
   | `planner.create_slot` (15), `planner.complete_slot` (13) | day planning |
   | `notes.add` (22) | capture notes |
   | `nutrition.log_meal` (14) | log meals |
   | `tasks.list`, `planner.show_day`, `notes.search` | the common reads the Assistant needs to ground an answer |
   | `journal.append`, `coaching.board_context` | common captures/grounding by judgement |
   | `assistant.report_limitation` | a genuine capability gap must stay recordable without a search first |

   The write names are the `assistant_actions` production frequencies from the full-catalog review.
   **Reads are not audited in production**, so the five read tools above are included by judgement,
   not evidence; they are the first candidates to revisit if the core is retuned. ~~Core membership is
   a constant in `ai/tool_discovery.py`, pinned by tests.~~ **Amended by
   [ADR-0049](0049-capability-core-surface.md):** core membership is declared on each Capability
   (`Capability.core`), and `ai/tool_discovery.py` derives the tuple from the registry, pinned by
   tests. The membership and its rationale are unchanged; only the declaration site moved.

2. **`assistant__search_tools` is a loop-level synthetic tool, not a Capability.** It lives in
   `backend/app/ai/tool_discovery.py` and is handled in `stream_turn` before registry resolution. It
   is deliberately absent from `CapabilityRegistry`, so trust, audit, undo, pending-action and
   unknown-capability code paths are untouched (an unknown call still records a limitation).
   Model-facing inputs: optional `query`, optional `domain`, `limit` 1–10 (default 6).

3. **Empty query returns the grouped domain manifest.** The result lists every tool in the 12
   product domains (`tasks`, `planner`, `goals`, `guidelines`, `notes`, `settings`, `coaching`,
   `fitness`, `nutrition`, `sleep`, `mental`, `journal`) as `name: one-line description` lines,
   with `[loaded]` on core entries — 66 tools in **~1.7k tokens**. This is the total-discoverability
   guarantee: the model can always enumerate everything it could have searched for. The loop-level
   `assistant` namespace is not listed as a domain (its only tool, `report_limitation`, is core).

4. **Query search is deterministic and additive.** Token-overlap ranking over name + description
   (name match weighs 3, description match 1), exact tool name wins and short-circuits, optional
   domain filter, `limit` respected. The result is a compact match list (tool name, one-liner,
   `loaded` flag); the loop appends the matched tools' full definitions to the **next** model step's
   `tools` array. No model call is involved in searching.

5. **No match is explicit and recoverable.** `{"status": "no_matches", ...}` tells the model to try
   broader/different words or call again with no query for the full manifest, and returns the valid
   domains. An invalid `limit`/`domain` returns a recoverable `invalid_arguments`/`no_matches`
   result, never an error that ends the turn. `hidden` Capabilities are filtered out of search,
   manifest and loading; they remain resolvable only by the internal undo/restore/view routes.

6. **Loading is deduped and capped.** Loaded definitions are appended once per turn; the whole
   turn's `tools` array is capped at `MAX_TOOL_DEFINITIONS = 40` (15 core + meta + 24 discovered).
   Hitting the cap returns an explicit message so the model can narrow its query. The cap cannot
   make a tool unavailable: a visible Capability the model names directly still resolves and runs
   through the trust spine, which is what makes this discovery additive rather than a gate.

7. **`MAX_CAPABILITY_STEPS = 5` still works.** A typical discovered flow is search (1) → loaded tool
   (2) → answer (3); a no-match retry, a second search and the call still fit in 4. No new loop
   policy or mode was added; the meta-tool is a special case of the existing tool-call handling.

8. **The discovery decision is logged at info level**: query, domain, matched Capability names,
   match count, newly loaded count and whether the cap was hit.

9. **The system prompt teaches discovery without changing its identity.** A paragraph is appended in
   `_system_prompt_for` (not in the `ASSISTANT_SYSTEM_PROMPT` constant, which another in-flight
   workstream edits): core tools are loaded; more via `assistant__search_tools`; never tell the user
   a capability does not exist, and never call `assistant.report_limitation`, before searching.

## Why client-executed rather than provider-native

LiteLLM's deferred tool loading only covers Anthropic-family providers; DeepSeek, the production
model, has plain function calling and no server-side tool search. Even where it exists, provider
tool search is opaque to this codebase: our Capabilities are not plain schemas — the trust spine
decides read/write/destructive handling, audit rows and undo specs per call, and a provider-side
filter would not be visible in `stream_turn`'s log or tests. Keeping discovery in the loop keeps
one code path for exposure, execution, audit and recovery.

## Risks

- **Mid-turn `tools` mutation on DeepSeek is unproven.** The loop sends a different `tools` array
  after a search step. Unit tests prove *our loop* list is correct (scripted model), not that the
  provider accepts/uses the changed array, nor how it affects prompt caching (a changed tools prefix
  may invalidate the cache for the rest of the turn, raising cost/latency; DeepSeek context caching
  identifies prefix reuse). **Required follow-up:** a 2–3 turn real-provider spike through LiteLLM
  confirming (a) the model calls a loaded tool after a search result, (b) cache-hit behaviour and
  per-step input tokens, (c) latency. Fallback if mutation is unsupported: do not append schemas
  mid-turn; instead return the search result and re-send the loaded definitions on the next turn —
  at the cost of the tool only being callable one turn later.
- **Search quality is lexical.** Exact names always work (property test over the registry), but
  natural-word queries can rank poorly (e.g. "restore" returns board-update before a no-match). The
  manifest and no-match message are the escape hatches; follow-up eval measures hit/no-match rates.
- **Core set is a judgement call.** Production audit covers writes only; the read tools are
  unmeasured. The first turn of a session no longer has every schema in context, so a model that
  ignores the prompt's search instruction has to do a discovery step before a non-core write.
- **Context cost moves rather than vanishes.** A turn that never searches is much cheaper; a turn
  that searches pays a model step plus the loaded definitions. The win is on average, not
  worst-case.

## Rejected alternatives

- **Keyword prefilter with a full-catalog fallback.** Still a lexical guess about intent; the
  ADR-0041 failure returns with more code. Discovery is model-driven for exactly this reason.
- **One generic dispatch tool instead of search.** A different agent design, and it still needs
  honest exposure of what exists.
- **Keep the full catalog and prune descriptions only.** Helps the constant factor, not the
  structural cost, and loses fidelity for rarely used destructive tools.
- **Feature flag / two modes.** The two modes only make sense if the old one stays exercised; a
  flag would keep the full-catalog path alive forever and split test coverage. The follow-up spike
  is the real go/no-go gate, not a runtime flag.
- **Search as a real Capability.** It is loop plumbing (it mutates the turn's tool array), not a
  domain action. Registering it would pull it into trust/audit/limitation code that must not change.

## Consequences

- **Per-step input drops from ~20.6k to ~6.0k tokens** for turns that do not search (67 → 16
  definitions); a search adds the manifest (~1.7k) or a compact match list plus the loaded
  definitions.
- **Silent unavailability is still structurally impossible.** Every visible Capability is in the
  manifest and searchable by exact name (property test over the registry), and a directly named
  visible Capability still executes. Discovery changes what is *offered*, not what is *possible*.
- **`hidden` is untouched.** It remains the only exposure switch; discovery never searches or lists
  hidden Capabilities.
- **Adding a Capability needs no exposure change**: it appears in search/manifest automatically.
  Renaming a core Capability fails the core-set test; a missing core
  tool is logged and stays searchable.
- **Tests.** `backend/tests/test_tool_discovery.py` covers core/manifest/ranking/limits/dedupe/cap/
  hidden/no-match/logging, the exact-name property over the registry, and scripted-LLM loop flows
  (initial surface, search→load→call, no-match recovery, direct visible call). The production-message
  regression now lives in `backend/tests/test_assistant_tool_exposure.py`: the exact 2026-10-26
  message searches and reaches `tasks.create`, which is core.
- **Supersedes ADR-0041's exposure rule, keeps its guarantee.** "Every turn sends the full catalog"
  is replaced by "every visible Capability is discoverable on demand"; no-starvation still holds.

## Status

Accepted 2026-10-26 on branch `feat/tool-discovery`. Follow-ups: (1) real-provider DeepSeek spike
for mid-turn `tools` mutation/caching; (2) production eval — starved requests, searches per turn,
search hit/no-match rate, steps per turn and input tokens against the full-catalog baseline — to
decide whether the core set and `MAX_TOOL_DEFINITIONS` should change; (3) revisit the read half of
the core set once read usage is measured.

## Addendum (2026-10-27): `learnings.create` joins the core

The core is now 18 tools (17 after the assistant-memory addendum, plus this one).
`learnings.create` was added after the 2026-10-27 production turn that asked to
"save it as a learning": the learnings domain had no Capability at all, so the
model used `notes.add`, which was core, and created a note list named "Learning".
The lesson-save gesture must be visible next to `notes.add` on every turn rather
than left to a discovery step the model may not take. The core + meta token test
still passes (≈5,111 tokens against the 6,000 limit), and the pinned core set in
`tests/test_tool_discovery.py` records the incident as the reason.

## Addendum (2026-10-28): the step budget is 12, and exhaustion is explicit

Point 7's sentence "`MAX_CAPABILITY_STEPS = 5` still works" is superseded.
Discovery costs a model step before the tool it loads can be called, a claim
correction costs a step, and a multi-intent ask chains several tools before the
answer step — so an ordinary turn could spend all five steps and never reach its
answer. On exhaustion the loop logged a warning, persisted whatever partial text
it had (possibly none) and emitted `done`: a silent empty reply with no signal
that the turn had been cut short (issue #303). Separately, the prompt named
non-core tools as if they were callable at step one ("prefer calling
`fitness__log_weight`", "call `nutrition__log` to find the meal"), which is the
same starvation defect one layer up.

`MAX_CAPABILITY_STEPS` is now **12**, pinned by
`backend/tests/test_assistant_turn_budget.py`. The bound stays a bound: a
confused model still cannot loop or grow the turn without limit. Exhaustion is
now user-visible: the turn emits an SSE `error` event with `STEP_BUDGET_EXHAUSTED`
and persists the same handoff (prefixed with any partial text) as the assistant
message, so a reload shows the truth instead of an empty reply. Every turn also
logs steps used, tools discovered and whether the budget was hit (feeds the #304
telemetry/eval work). The prompt and every visible Capability description now
name only tools the initial offered set provides, phrasing anything non-core as a
search instruction (`tests/test_assistant_prompt_coherence.py`). No other loop
policy, trust path, pending-action path, discovery-additivity rule or
`MAX_TOOL_DEFINITIONS` changed.
