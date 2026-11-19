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
  at the cost of the tool only being callable one turn later. **Resolved 2026-10-28:** the spike ran
  (see the addendum below); the mutation is honoured, appended definitions do not invalidate the
  cache, and no fallback is required.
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

Accepted 2026-10-26 on branch `feat/tool-discovery`. Follow-up (1), the real-provider DeepSeek
spike for mid-turn `tools` mutation/caching, ran on 2026-10-28: the mutation is honoured, the cache
is not invalidated by appended definitions, and no fallback is required (see the 2026-10-28
addendum, which also records the per-step token/latency/cost baseline). Remaining follow-ups: (2)
production eval — starved requests, searches per turn, search hit/no-match rate, steps per turn and
input tokens against the full-catalog baseline — to decide whether the core set and
`MAX_TOOL_DEFINITIONS` should change; (3) revisit the read half of the core set once read usage is
measured.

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

## Addendum (2026-10-28): real-provider spike — mid-turn `tools` mutation is honoured

The Risks section's named gate — "mid-turn `tools` mutation on DeepSeek is unproven" — was the
go/no-go for this ADR. It is resolved: **DeepSeek honours a changed `tools` array between steps of
one turn, so the documented next-turn fallback is not required and no production code changes —
the only addition is the spike script itself, plus documentation.** Evidence: a real-provider run on
2026-10-28 with
`deepseek/deepseek-v4-flash` through LiteLLM 1.103.2.

### Method

`backend/scripts/spikes/deepseek_tool_mutation.py` (not CI, not a pytest test) drives the real
`LiteLLMClient` built by `get_llm_client(settings.simple_model)` — the same factory
`get_assistant_llm()` uses — with the real system prompt (`_system_prompt_for`), the real 18-tool
core plus meta-tool (`initial_tool_definitions`) and the real `ToolDiscovery`. It reproduces the
loop's step behaviour locally instead of calling `stream_turn`, which is DB-bound (conversation,
trust spine, persistence): the spike needs no database and writes no user data.

The scenario:

1. **turn1-discovery** — step 1 offers the 19 initial tools (18 core + `assistant__search_tools`);
   the user asks for a non-core action in a natural sentence ("Last night I went to bed at 11:40pm
   and woke up at 7:10am, and the quality was good — can you log that for me?"). The model is
   expected to call the meta-tool; the spike runs the real `ToolDiscovery.search()`, appends the
   matched definitions to the next step's `tools`, and the model must then call `sleep.log`, which
   is not core.
2. **turn2-loaded-followup** — a follow-up turn that starts with `sleep.log` already loaded (the
   shape the documented fallback would produce): no search should be needed, and its cache numbers
   are the comparison for the mid-turn-mutated turn.
3. **probe-A/B/C** — controlled cache probes: identical system prompt and messages with (A) the
   core tools, (B) the core tools plus one appended definition, and (C) the same request under a
   different clock line (a new turn).
4. **turn3-direct-full-catalog** — the same non-core ask with all 75 visible definitions offered and
   no discovery step: the no-starvation comparison.

Every request mirrors `LiteLLMClient.stream_chat` (model, key, messages, `tools`, `tool_choice`,
timeout, streaming fragment assembly) with one addition, `stream_options={"include_usage": true}`,
because `stream_chat` discards usage and the spike must record tokens/cache fields. The step after a
tool call receives a clearly marked synthetic result: no Capability runs and no user data is
touched. `litellm==1.103.2` surfaces DeepSeek's cache-read count as
`prompt_tokens_details.cached_tokens`; the provider's raw `prompt_cache_hit_tokens` /
`prompt_cache_miss_tokens` are normalised into it (a direct HTTP probe confirmed both raw fields
exist; LiteLLM does not expose them separately, and it exposes no cache-creation field because
DeepSeek charges none).

### Raw numbers

Single run, 2026-10-28 21:22 IST. `cached` is `prompt_tokens_details.cached_tokens`; `cost` is
LiteLLM's per-call estimate.

```
turn                      | step | offered | prompt | cached | output | cost_usd | latency_ms | tools_called
--------------------------+------+---------+--------+--------+--------+----------+------------+----------------------------
turn1-discovery           | 1    | 19      | 6,618  | 896    | 59     | 0.000896 | 1,147      | assistant__search_tools
turn1-discovery           | 2    | 25      | 7,940  | 6,528  | 204    | 0.000354 | 1,531      | sleep__log
turn1-discovery           | 3    | 25      | 8,177  | 7,936  | 36     | 0.000082 | 1,728      | -
turn2-loaded-followup     | 1    | 20      | 6,962  | 6,528  | 278    | 0.000251 | 2,165      | sleep__log
turn2-loaded-followup     | 2    | 20      | 7,273  | 7,040  | 33     | 0.000076 | 1,215      | -
probe-A-core-first        | 1    | 19      | 6,601  | 6,400  | 16     | 0.000059 | 667        | -
probe-A-core-repeat       | 1    | 19      | 6,601  | 6,400  | 26     | 0.000065 | 808        | -
probe-B-loaded-first      | 1    | 20      | 6,876  | 6,656  | 32     | 0.000072 | 795        | -
probe-B-loaded-repeat     | 1    | 20      | 6,876  | 6,656  | 29     | 0.000070 | 831        | -
probe-C-new-clock         | 1    | 19      | 6,601  | 896    | 28     | 0.000875 | 971        | -
turn3-direct-full-catalog | 1    | 75      | 18,827 | 2,816  | 154    | 0.002502 | 1,181      | sleep__log
turn3-direct-full-catalog | 2    | 75      | 19,014 | 18,816 | 35     | 0.000107 | 1,086      | -
```

Totals: 12 model calls, **108,366 input tokens (77,568 cached), 930 output tokens, $0.00541**;
per-step latency 0.7–2.2 s (each step is a streamed completion, so latency is wall-clock to the end
of the stream). The scenario's calls: turn 1 searched with query "log sleep", which loaded six
definitions (`sleep.delete_log`, `sleep.log`, `fitness.delete_log`, `fitness.log_weight`,
`fitness.log_workout`, `mental.delete_log`; 19 → 25 offered), then the model called `sleep__log`
with schema-valid arguments (`bed_time 23:40`, `wake_time 07:10`, `quality_score 4`, `date
2026-10-28`) and answered on step 3. The catalog on `main` at the time of the run: 75 visible tools,
57 non-core (the issue's 76/58 predate later core additions).

### Findings

1. **The mutation is honoured (gate passes).** The changed `tools` array was used on the very next
   step: search → load → call → answer completed in 3 of the 12 available steps. There is no
   provider-side session state to invalidate; each step is a fresh completion that receives the
   loop's current `tools` list, and the model treats the appended definition as callable
   immediately.
2. **Appending definitions does not invalidate the prompt cache.** On the grown step the cache hit
   was 6,528 of 7,940 tokens (82%), and the answer step 7,936 of 8,177 (97%); the loaded step cost
   $0.00035 versus $0.00090 for step 1 (which paid the cold first-request price apart from the
   static prompt prefix). The controlled probe confirms it: with the core tools 6,400 tokens are
   cached, and with `sleep.log` appended 6,656 are cached — the definition adds 275 input tokens and
   the cached prefix actually grows by 256 tokens, i.e. append-only growth keeps the prefix
   reusable. The risk's "a changed tools prefix may invalidate the cache for the rest of the turn"
   does not materialise because discovery only ever appends to the small core prefix.
3. **The system prompt's clock line, not discovery, resets the cache between turns.** Probe C sent
   the identical request under a different clock line and cached only 896 of 6,601 tokens (13.6%) —
   the static prefix before the clock, because the clock sits ahead of the tools array and history.
   This is a pre-existing property of `_system_prompt_for` (every new turn stamps a new minute), not
   something discovery adds; it also explains why the follow-up turn's 93.8% step-1 cache hit here
   is optimistic (the spike reuses one system prompt across turns, while production rebuilds it per
   turn). For #304/T5 this means the first step of a new turn pays full input tokens even when the
   previous step was almost entirely cached.
4. **An already-loaded tool is called directly.** Turn 2 step 1 offered 20 tools (initial +
   `sleep.log`); the model called `sleep__log` with no search and answered in 2 steps. So the
   fallback's "loaded set for the following turn" shape is sufficient to skip discovery when the
   tool is pre-loaded, even though the shipped loop starts each turn core-only.
5. **The no-starvation comparison holds.** With all 75 visible definitions offered, the model called
   `sleep__log` directly with no search (18,827 input tokens, 2 steps, $0.00261). The same action
   through discovery cost $0.00133 for turn 1 (3 steps) plus $0.00033 for the follow-up turn versus
   $0.00261 for the full-catalog turn: discovery is ≈2× cheaper even after paying the extra search
   step, because the offered surface is 6.6k tokens instead of 18.8k. The trade is one extra model
   step (≈1.5 s here).

### Conclusion

- **Fallback NOT required.** The provider executes the changed `tools` array on the next step, so
  schemas stay appended mid-turn and the search result's "callable on your next step" instruction is
  accurate. Per the issue's acceptance criteria, the passing spike means **no production code
  changes**: the loop, prompt, `tool_discovery.py` and tests are untouched, and the only new file is
  the spike script; the fallback path was not implemented.
- `MAX_TOOL_DEFINITIONS`, hidden filtering, additivity and the trust paths are untouched: the spike
  never executes a Capability and `stream_turn` was not modified.
- **#304/T5 baseline.** The table above is the recorded baseline for the eval/telemetry work: a
  discovery turn costs ~6.6k input tokens on step 1, ~7.9k on the search step (82% cached), ~8.2k on
  the answer step (97% cached); the full-catalog alternative costs ~18.8k on step 1. Per-step
  latency sat at 0.7–2.2 s and the whole 12-call scenario cost about half a cent.
- Caveats: one run on one model, and model behaviour is stochastic (an earlier draft of the same
  follow-up ask made the model search instead of calling the already-loaded tool — it still reached
  `sleep_log`); DeepSeek's cache is account-wide, so absolute cached-token numbers include cache
  state from recent identical traffic; latency is a single-run sample, not a distribution.

A negative or ambiguous result would have triggered the documented fallback in `stream_turn` with
scripted loop tests; this run's positive result is why no such change shipped.
## Addendum (2026-10-28): the AI stack is measured, and core membership needs evidence (#304)

Every "measure in production" follow-up on ADR-0041/0042/0043/0047 was
impossible: 23 model-call sites, ~21 prompt tasks, no token/latency/step or
tool-selection data, reads unaudited. Two seams now close that gap.

**`ai_llm_calls` telemetry.** One row per call made through the LLM seam:
`id`, `user_id?` (null for system work), `conversation_id?`, `message_id?`,
`purpose` (caller-set short label: `assistant_turn`, `tool_parse`,
`extraction`, `task_similarity`, `weekly_plan`, `reflection`, …), `model`,
`provider`, `input_tokens?`, `output_tokens?`, `latency_ms`, `step_index?`,
`tool_name?`, `status` (`ok|error`), `error_class?`, `created_at`. **No prompt or
response content** — it is a metrics table, not a transcript.
`ai/telemetry.py::llm_call_scope` is the enable switch and carries the caller's
turn/user context plus the DB session the row commits with;
`LiteLLMClient.complete` / `complete_tool_call` / `stream_chat` write exactly one
row per call, failures included, from LiteLLM's reported usage (NULL when
absent — never a guess) and a monotonic timer. A call outside a scope writes
nothing, deliberately: telemetry must not open a second SQLite writer from
inside the caller's transaction. The assistant turn is instrumented per model
step (`assistant_turn`, `step_index`, turn ids); streaming asks providers for a
usage chunk so a turn's tokens are real. The scope is captured when a stream is
created, not read from the contextvar at recording time, because an SSE turn
resumes each step in a fresh task context. **Retention:** rows are kept **90
days** and purged daily by the scheduler via the core-owned retention seam
(`purge_old_llm_calls` → `core/purge.py`, ADR-0025). Chosen rather than keeping
forever because a metrics table that is never pruned eventually outgrows the
SQLite budget, and 90 days spans a release cycle for comparisons.

**Streamed calls and token accounting.** A streamed completion only reports
usage if the request asks for it, so `stream_chat` sends
`stream_options={"include_usage": True}` (additive; a provider that does not
support it simply omits the usage chunk and the row keeps NULL tokens). The
final usage-only chunk has empty `choices`, so the loop skips it after adding
its usage. `input_tokens` is LiteLLM's `prompt_tokens`, which already includes
any cached prefix (DeepSeek also reports `prompt_tokens_details.cached_tokens`);
the schema deliberately keeps only input/output tokens and no cache column. The spike addendum
above records what that cache looks like on real turns, including that a new
turn resets the cache to ~14% because the clock line changes. If cache-hit
tuning becomes a goal, a cache column is the additive next step.

**Tool-selection eval.** `backend/scripts/eval/tool_selection.py` +
`backend/tests/evals/tool_selection_seed.jsonl`: 44 asks derived from the local
read-only production conversation snapshot and its `limitations` table, fully
sanitized (names, dates, weights, brands, locations, links and personal details
rewritten; the loader rejects emails, URLs and phone-like digit runs).
Offline (default, no network) validates the seed and reports step-one coverage;
live (`--live`, gated by `JARVIS_EVAL_LIVE=1`, not in CI because it costs real
tokens) runs the model through the same exposure a turn gets and reports
hit@1 / hit@loaded / no-match with latency and tokens. `make eval-tools` runs
the offline report.

**Core-admission policy.** `Capability.core` (the always-on 18), the discovery
prompt/descriptions, and the step/tool budgets are now evidence-gated:

1. Adding or removing a core tool must cite production `ai_llm_calls` evidence
   or the `make eval-tools` baseline (offline coverage, or a `--live` delta).
   Judgement-only changes are not accepted; the read half of the core is
   explicitly the first candidate once read usage is measured.
2. A budget change (`MAX_CAPABILITY_STEPS`, `MAX_TOOL_DEFINITIONS`) requires the
   measured delta — steps-per-turn distribution, latency and token cost — not a
   hunch.
3. `MAX_TOOL_DEFINITIONS` stays a context cap, never a selection knob.
4. The eval seed stays ≤50 asks and sanitized; adding a case to cover a real
   regression is the preferred response to a mis-selection.

**Baseline (2026-10-28, `deepseek/deepseek-v4-flash`, 44 asks, one live sweep).**
hit@1 **35/44 (79.5%)**, hit@loaded **36/44 (81.8%)**, no-match 3/44, errors 0;
77.7 s total (1,766 ms/ask), 444,308 input / 6,192 output tokens. Offline
coverage before the sweep: 21/41 expected tools core at step one, 20/41 loadable
via search, 0 missing, 3 no-capability asks. The live misses are the useful
part: two asks reached no tool at all (`planner__create_slot` for a time-window
slot, `fitness__log_workout`), and three non-core-only intents
(`mental__log_session`, `guidelines__list`, `notes__lists`) lost to a core
neighbour (`tasks__list`, `notes__search`) rather than taking a discovery step.
Those are candidates for description/prompt work or core reconsideration — with
this baseline as the before/after, not by feel.

## Addendum (2026-11-19): the cap is one leg of the tool-surface guard (#529)

`MAX_TOOL_DEFINITIONS` (40) is now one of three pinned legs of the tool-surface guard, alongside the
core-set char budget and the per-domain allowances in `tests/test_tool_surface_budget.py`. Changing
the cap needs measured evidence recorded here. See ADR-0042 addendum #12.
