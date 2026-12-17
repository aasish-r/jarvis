# Jarvis — Architecture

Jarvis is a personal life-management product whose primary surface is a **Conversation** with a single Assistant that both answers questions and performs actions across the modules it exposes to the Assistant. That is deliberately narrower than "every module": the reviewed [coverage contract](#assistant-coverage-contract) records which domains are Assistable and why the rest are exempt. Domain vocabulary lives in [`GLOSSARY.md`](../GLOSSARY.md); durable decisions are recorded in [`docs/adr/`](./adr/).

What the product is for is stated in [`docs/vision/README.md`](./vision/README.md); this document describes how it is built today.

## System overview

```
                    ┌──────────────────────────────────────────┐
                    │              Frontend (SPA)                │
                    │  Conversation   │  Side Panel              │
                    │  (left rail)    │  Pane  |  Workspace      │
                    └────────┬────────┴──────────┬──────────────┘
                             │ SSE / JSON        │ View Components
                             ▼                   ▲
                    ┌──────────────────────────────────────────┐
                    │           FastAPI backend                 │
                    │                                           │
                    │   Conversation ──▶ Assistant agent loop   │
                    │                       │                   │
                    │                       ▼                   │
                    │              Capability registry          │
                    │   (full catalog · trust spine · audit)    │
                    │                       │                   │
                    │        ┌──────────────┼──────────────┐    │
                    │        ▼              ▼              ▼    │
                    │   Domains (34)   AI services   Effects    │
                    └────────┬──────────────────────────────────┘
                             ▼
        SQLite (60+ tables, Alembic; WAL, 10 s busy timeout, ADR-0063) · GCS backups · LLM via LiteLLM
```

Async work (notifications, scheduled extractions) runs on the in-process scheduler.

**No `BaseHTTPMiddleware`.** Every middleware is pure ASGI (`RequestIDMiddleware`, `EffectsMiddleware`). `BaseHTTPMiddleware` runs the app in a separate task under an anyio cancel scope, and anyio cancellation is level-triggered: when a client leaves a stream, every later `await` is cancelled too, so a half-done SQLite flush and the connection teardown after it were cut off and the connection kept the write lock; every write then failed with "database is locked" until a restart (#570). For the same reason, cleanup that must finish runs shielded: the `/turn` stream's unwinding, `get_db`'s commit and rollback, and the telemetry flush. A step the `/turn` route cancels mid-flush leaves its session unable to commit; `get_db` then rolls back with a warning instead of committing (which raised `PendingRollbackError`), and any other flush error a handler swallowed is raised as itself.

## The Conversation (primary interface)

- **Agent loop** — `backend/app/ai/assistant.py::stream_turn`. Hand-rolled on the `LLMClient` protocol (`ai/llm.py`, ADR-0010), injected by the turn endpoint's `get_assistant_llm()`; no agent framework (ADR-0003). Each cross-cutting decision is a named policy (`ClaimCorrection`, `LimitationCapture`, `ViewDedup`) around the loop (ADR-0015), and the confirmation card is built by one `confirmation_view(pending)` shared with the invoke route. The loop is bounded to `MAX_CAPABILITY_STEPS = 12` model steps per turn (raised from 5 because discovery and claim correction each cost a step — ADR-0043 addendum), grounded in the user's local time via `core/time.py` (ADR-0008), and guarded against **unbacked write claims**: if a streamed reply claims a write no tool performed, it retracts and corrects (`MAX_CLAIM_CORRECTIONS`). A turn whose only Capability calls are prose reports (`Capability.reports`, such as `focus.week` and `finance.summary`) is answering, not claiming, so the check stands down for it: their figures ("no salary recorded", "3 blocks completed") are not writes. The detector itself ignores negated ("no salary recorded", "haven't logged"), already-true ("already saved") and quoted mentions. **Exhaustion is explicit, never a silent truncation:** when all 12 steps are spent without an answer, the loop emits an SSE `error` event carrying the `STEP_BUDGET_EXHAUSTED` handoff ("I couldn't finish that in one turn — here's what I completed. Want me to continue?") and persists that same handoff (prefixed with any partial text) as the assistant message. It also logs one line per turn with steps used, tools discovered, and whether the budget was hit. A turn's model history is the saved messages' text up to its own user message (#562); an earlier reply whose turn called Capabilities is preceded by a short replay of those calls (names only, each answered "Earlier call; the full result is not kept"), so the model knows that reply came from those reads and does not disown it (#564).
- **Capability registry** — `backend/app/ai/capabilities/__init__.py::build_default_registry` registers 60+ capabilities across namespaces (`tasks`, `planner`, `goals`, `guidelines`, `settings`, `view`, `assistant`, `fitness`, `nutrition`, `sleep`, `mental`, `notes`, `learnings`, `memory`, `journal`, `reflections`, `suggestions`, `progress`, `health`, …). Each `Capability` declares its permission scope and whether it is `hidden`; the registry rejects duplicate names, and views render through `views.render()` (ADR-0012). The contract (`capabilities/contract.py`) also defines `PermissionScope` (`read` / `write` / `destructive`), `CapabilityResult`, `UndoSpec`, `ViewReference`, and an optional `CapabilityContext.today` (the turn's user-local date).
- **Tool exposure** — a turn starts with the always-on core plus the loop-level `assistant__search_tools` meta-tool, ~5.1k tokens instead of the ~17.4k the full catalog costs today (~20.6k before ADR-0042's trimming, ADR-0043). Core membership is declared on the Capability itself (`Capability.core`, ADR-0049), so `ai/tool_discovery.py::core_tool_names()` derives the 18-name tuple from the registry and the two cannot drift; ADR-0043's discovery mechanics stand (its "constant in tool_discovery.py" sentence is amended). Searching is model-driven and additive: an empty query returns the grouped manifest of every other visible capability (full discoverability), a query appends the matched definitions to the next step's `tools` array, and a visible capability named without a search still executes. Nothing is silently prefiltered; `hidden` (undo/restore adapters, `view.show`, `memory.restore`/`memory.clear_all`) remains the only exposure switch, so ADR-0041's no-starvation guarantee holds. The mid-turn `tools` mutation/caching behaviour on DeepSeek was the ADR's named gate and has now been measured on the real provider (2026-10-28 spike, `backend/scripts/spikes/deepseek_tool_mutation.py`): after a search the model called the newly appended `sleep__log` on the very next step (no fallback required), the grown step stayed 82% prompt-cached and the answer step 97% because discovery only appends to the cached core prefix, and the same action with the full 75-tool catalog offered was ≈2× more expensive (18.8k vs 6.6k input tokens per first step) even after paying the extra search step. The system prompt's clock line, not discovery, resets the cache at each new turn (13.6% hit on a fresh turn). Per-step tokens/latency/cost from that run are the recorded baseline for #304/T5 (ADR-0043 addendum). Still one agent, not a specialist swarm (ADR-0002). `learnings.create` is core: a lesson-save request must never fall back to `notes.add` (2026-10-27 incident). **Prose coherence:** the system prompt, the discovery paragraph, the meta-tool definition, and every visible Capability description may only name tools the initial offered set provides; anything non-core is phrased as a search instruction instead (`tests/test_assistant_prompt_coherence.py`, issue #303). Naming a non-core tool is the same defect as ADR-0041's starvation one layer up — an instruction the offered surface cannot honour. **Size guard:** `backend/tests/test_tool_surface_budget.py` pins what a turn pays — a char budget on the core set plus meta-tool, a per-domain allowance on the discoverable tools, and the 40-definition cap — instead of a whole-catalog ceiling (ADR-0042 addendum #12).
- **Trust spine** — `backend/app/ai/trust.py::execute`. `read` runs freely; `write` auto-applies and, when it declares an `UndoSpec`, records an undoable `AssistantAction`; `destructive` always stages a `PendingAction` for explicit approval and records an undo when it declares one (ADR-0026). Undo captures and restores flow through the generated snapshot seam (`ai/serialization.py`, ADR-0009). Every mutating call is audited (`ai/audit.py`).
- **Turn endpoint** — `POST /api/conversation/turn` → `stream_turn`, persisting the user message, streaming the model, executing capabilities, then persisting the assistant message. SSE event types: `thinking`, `token`, `reset`, `view`, `confirmation`, `data_changed`, `error`, `done`. The frontend consumes SSE with a raw `fetch` reader (`frontend/src/api/conversation.ts`) so it can send the Bearer token; `EventSource` is not used.
- **Persistence** — `domains/conversation/models.py`: `conversations` (one active per user via a partial unique index) and `messages` (role, content, `view_references`). Pending/undo state lives in `domains/assistant_actions/models.py` (`pending_actions`, `assistant_actions`) via the model-parameterized `PendingStore` (`core/pending.py`, ADR-0022).
- **Per-turn standing context** — `ai/turn_context.py::build` assembles the user's remembered facts into a bounded digest (≤20 active `memories`, ≤2,500 chars, schedule-bearing first with their next occurrence pre-resolved, no ids) and `_system_prompt_for(now, standing_context)` appends it after the clock. The same seam also carries `ai/turn_context.py::build_active_review`, a bounded block naming the suggestion whose review Pane is in the active Panel Set (id, type, current editable state incl. the repeat label, and the instruction to resolve "this"/"it" to it) — re-read from the record every turn so Pane edits the user made on the right are visible to the model. This is the one seam where per-user knowledge enters a turn; guidelines or learnings could join it later without a second refactor (ADR-0048).
- **Approval / undo / view actions** — `/pending-actions/{id}/approve|reject`, `/actions/{id}/undo`, and `/actions/invoke` (an allowlist for actions a rendered View Component may trigger).

### Assistant coverage contract

The Assistant is not advertised as covering "every module" until the registry
actually does. `backend/app/ai/capabilities/coverage.py` is the one reviewed
place that decides, for every directory under `backend/app/domains/`, whether
the domain is **covered** (a visible read derived from the real registry plus a
declared primary write) or **exempt** with a reason and where the gap is
handled. `backend/tests/test_capability_coverage.py` enforces it on every suite
run: a new domain without a decision fails with instructions, a declared write
that was renamed or hidden fails, and an empty exemption fails.

The read lists below come from the `CapabilityRegistry`: a visible `read`
Capability named `<domain>.*` is derived by namespace and cannot drift from
`capabilities/__init__.py`, while a domain whose Assistant namespace differs from
its directory name declares its read explicitly (`Covered.reads` — #301 exposes
the three reflection stores as one `reflections.*` namespace). A declared read is
still validated against the registry (exists, visible, read scope); only the
primary write is a judgement recorded here. This table is generated by
`coverage_table()`.

| Domain | Status | Assistant surface |
| --- | --- | --- |
| `assistant_actions` | exempt | Pending actions and undo recipes are the trust spine's own bookkeeping; the user acts through Conversation affordances. _(internal, never Assistant-facing)_ |
| `audit` | exempt | The AI audit trail is a diagnostic record, not user content. _(internal, never Assistant-facing)_ |
| `coaching` | covered | reads: coaching.board_context, coaching.methods, coaching.plan_vs_actual, coaching.review_day; write: `coaching.review_week` |
| `comments` | covered | reads: notes.comments; write: `notes.comment` |
| `conversation` | exempt | The Conversation is the Assistant's transport, not a domain it reads. _(internal, never Assistant-facing)_ |
| `daily_reflections` | covered | reads: reflections.daily; read-only (The daily reflection is generated by the scheduler from the day's records; the user has no write surface for it, only a read.) |
| `events` | exempt | Generic one-off records exist for reflections; no product surface reads them today. _(not planned in #299; revisit with a user-facing event surface)_ |
| `finance` | covered | reads: finance.list_transactions, finance.summary; write: `finance.log_expense` |
| `fitness` | covered | reads: fitness.deficit, fitness.weight_trend; write: `fitness.log_workout` |
| `foods` | exempt | The food catalogue and unit conversions are nutrition's inputs. _(internal, never Assistant-facing)_ |
| `gcal` | exempt | Calendar reads are deliberately deferred: the busy/free rollup already feeds the day plan, and a calendar read capability is a separate product decision. _(#302 (T3) non-goals — separate decision)_ |
| `goals` | covered | reads: goals.list; write: `goals.create` |
| `guidelines` | covered | reads: guidelines.list; write: `guidelines.create` |
| `health` | covered | reads: health.summary; write: `health.log_episode` |
| `health_connect` | exempt | The Android ingest boundary owns records through sleep/fitness/wellbeing. _(internal, never Assistant-facing)_ |
| `journal` | covered | reads: journal.read, journal.search; write: `journal.append` |
| `learnings` | covered | reads: learnings.list; write: `learnings.create` |
| `limitations` | exempt | Capture-only diagnostic store: the Assistant writes limitations for product triage; there is no user record to read back. _(internal diagnostic capture; revisit if limitation review becomes a surface)_ |
| `memory` | covered | reads: memory.list; write: `memory.remember` |
| `mental` | exempt | Focus habits and the focus dashboard only; #550 removed mood logging (the log table and its write surface), so there is no Assistant surface. _(#550 (done) — focus habits pending a separate decision)_ |
| `monthly_reflections` | covered | reads: reflections.monthly; read-only (The monthly reflection is generated by the scheduler; it has no user write surface.) |
| `notes` | covered | reads: notes.comments, notes.lists, notes.search; write: `notes.add` |
| `notifications` | exempt | Delivery infrastructure plus the inbox UI; no Assistant read has been requested. _(not planned in #299; revisit if notification review becomes a surface)_ |
| `nutrition` | covered | reads: nutrition.log; write: `nutrition.log_meal` |
| `planner` | covered | reads: planner.show_day; write: `planner.create_slot` |
| `profiles` | exempt | Body facts are inputs to fitness targets, not a record the Assistant reads. _(not planned in #299; revisit with a profile surface)_ |
| `progress` | covered | reads: progress.summary; read-only (The transformation-calendar aggregation owns no records and writes nothing; it has no user write surface.) |
| `settings` | covered | reads: settings.read; write: `settings.update` |
| `sleep` | covered | reads: sleep.summary; write: `sleep.log` |
| `suggestions` | covered | reads: suggestions.list; write: `suggestions.update` |
| `tasks` | covered | reads: tasks.list; write: `tasks.create` |
| `timetable` | exempt | No Assistant capability until the sleep/timetable analysis (#314) decides the model. _(#314 analysis (no implementation yet))_ |
| `weekly_summaries` | covered | reads: reflections.weekly; read-only (The weekly summary is generated by the scheduler from journals, goals, progress and wellbeing; it has no user write surface.) |
| `wellbeing` | exempt | Device telemetry rolled up for Planner/rail reads; no domain read is planned. _(not planned in #299; revisit with a wellbeing surface)_ |

Coverage is about the Assistant's surface, not the domain's existence: an
exempt domain needs no new Capability, View Component or screen, and a covered
one needs no second list. Later reads move their domain to covered in the same
change that registers the Capability (T2/#301, T3/#302).

The Conversation **bypasses the extraction pipeline** (ADR-0004): it calls typed Capabilities directly and never fans a turn through extraction. The Journal stores its entries in `input_sources` (the Journal's own storage, retained per the ADR-0051 phase-B addendum), so `journal.append` writes an entry there through the journal domain — but it never turns the turn into an input record or calls extraction (the `stale` flag lets the nightly scheduler re-extract an appended entry). Journal/fitness extraction is a **capture-and-review** pipeline, not the canonical write path (ADR-0051): the typed extractor (`ai/extraction_pipeline.py`) returns items validated against the Capability/domain input models (`ai/extraction_items.py`), they are staged in the suggestions bell and materialized through the owning domain's service, and the second LLM dedupe judge was deleted in phase B of #311. Every entry point that can create a task — the Assistant Capability, the Tasks UI's `POST /api/tasks`, the extraction/fitness materializer and the Android device quick-add route — goes through the one tasks creation service (`domains/tasks/creation.py::create_task_request`), so there is one duplicate policy (ADR-0039, amended for #313: an **open** same-intent task gates the create, a task **completed within the 30-day window** is created past and returned as context) and one audit/effect/undo outcome per gesture. The similarity judge is a cheap-tier call (`Settings.task_similarity_model`; the client is injected, never built inside `ai/task_similarity.py`) recorded through the T5 telemetry seam under the `task_similarity` purpose.

## Side Panel and View Components

- The shell (`frontend/src/components/AppShell.tsx`) is a persistent left Conversation plus a right zone. A module route renders the **Workspace** (expanded); the root route renders the **Panel Set**. On desktop a Workspace opens beside the Conversation, which stays open on the left; the chevron in its header (or Ctrl+.) collapses it to a slim rail, one remembered choice rather than per page. Below `md` the Conversation is a Drawer opened from the top bar's menu, so it never covers the page.
- **View Components** are registered by id in `frontend/src/viewComponents/index.ts` against the registry in `viewComponents/registry.ts` (19 components: `tasks.list/board/backlog/today/whiteboard`, `planner.dayCalendar/sessionResolution`, `goals.list`, `guidelines.list`, `notes.list`, `memory.list`, `assistant.confirmation`, `suggestions.review`, `fitness.weight_trend/deficit`, `nutrition.log`, `coaching.planVsActual`, `finance.overview/trends`). Each declares whether it renders as a Pane, a Workspace, or both, and an action allowlist naming the Capabilities it may invoke; a `fill` view (the whiteboard) owns the full Pane height. The backend keeps the renderable surface in `backend/app/ai/capabilities/views.py` (`VIEW_COMPONENTS`, 20 specs, `view.show`); `views.render()` is the one render seam — a spec may declare a `params_schema`, and then every emission (including `view.show`) is validated at that seam so a renamed payload field fails instead of blanking a Pane. The import-time cross-check validates each spec's actions against the Capability registry, and backend↔web contract parity — id, title, form, fill, and every action's Capability, one-way (web ⊆ backend, since devices invoke backend-only actions) — is pinned by `backend/tests/test_view_component_ids.py` (ADR-0012).
- **A confirmation is a question in the Conversation, not a Pane view.** `assistant.confirmation` renders inline in the transcript (`AssistantConversation` → `ConfirmationCard`) at the message that staged it, on every route and in the phone Drawer; a card's staged write (`/actions/invoke` saves no message) shows after the last message until answered. One copy, so there is nothing to keep in sync: answering resolves it to a one-line state. `useConversation` keeps it out of the Panel Set and exposes `awaitingApproval`; the shell opens a collapsed rail/Drawer when a new one arrives and marks the collapsed rail with an attention dot.
- **One host, both forms** — `viewComponents/ViewComponentHost.tsx` resolves a component id and renders it, injecting the id, its action allowlist, and (Workspace only) the optional affordances (`onOpenDetail`, `onEdit`, `nested`, `onActionComplete`). `hooks/useViewActionInvoker.ts` owns the whole view-write lifecycle — `run()` guards the allowlist, single-flights the call (exposing both the `actionId:itemId` key and `busyItemId`), applies/rolls back the optimistic change, routes a pending confirmation, composes the toast copy and offers Undo; `invoke()` remains the bare verb for the Tasks bulk bar, which keys its state by action and owns its own notices. Pane and Workspace therefore present one interface rather than per-form prop types (ADR-0013).
- A turn that renders a View Component replaces the Panel Set; a turn that renders none leaves it in place. A read Capability's views surface only when the turn wrote nothing (`ViewDedup` in `app/ai/assistant.py`), so lookups made on the way to a write never reach the Panel Set. Stacked Panel Set sections are content-height and never shrink; the set scrolls as one (`PanelSet.tsx` / `ViewPanel.tsx`). See `GLOSSARY.md` for the Pane/Workspace/Panel Set vocabulary.

## Server-declared cache effects (ADR-0005)

Write endpoints declare the resources they made stale through one typed seam: `EffectResource` (26 closed `StrEnum` tokens) plus `write_effect(resource, identity)` in the service layer, collected per request via `backend/app/core/effects.py` (`emit_effect` / `drain_effects`). The wire format stays `resource` or `resource:identity` (ADR-0007). Pure-ASGI `EffectsMiddleware` attaches them as `X-Data-Effects` on non-streaming responses; the streaming `/turn` emits a `data_changed` SSE event after commit instead. The client maps each resource to its React Query keys in `frontend/src/lib/effects.ts` — a typed literal union built from the factories in `frontend/src/lib/queryKeys.ts` (ADR-0005 amendment), contract-tested against the backend enum from both lanes: the frontend test pins the backend enum and `backend/tests/test_effects_contract.py` reads `lib/effects.ts`, so a backend-only token addition fails CI instead of silently leaving stale UI. Writes invalidate via the axios interceptor in `frontend/src/api/client.ts`. The interceptor keeps that invalidation as the response's `effectsSettled` promise, so a write that needs fresh data after it resolves awaits `awaitReconciled(response)` instead of hand-invalidating. The same interceptor attaches the one normalized failure shape from `frontend/src/api/errors.ts` (`normalizeApiError` / `apiErrorOf`), so call sites never re-derive the backend's `detail` envelopes.

## Domains and data

The backend is 34 vertical slices under `backend/app/domains/`, each with its own models, service, router, and schemas:

`assistant_actions`, `audit`, `coaching`, `comments`, `conversation`, `daily_reflections`, `events`, `finance`, `fitness`, `foods`, `gcal`, `goals`, `guidelines`, `health`, `health_connect`, `journal`, `learnings`, `limitations`, `memory`, `mental`, `monthly_reflections`, `notes`, `notifications`, `nutrition`, `planner`, `profiles`, `progress`, `settings`, `sleep`, `suggestions`, `tasks`, `timetable`, `weekly_summaries`, `wellbeing`.

The data layer is **60+ user-scoped tables** built by **Alembic migrations** (`backend/alembic/versions/`). User-owned rows share one model base: `OwnedBase` (UUID `id`, `user_id` FK, `created_at`) plus `TimestampMixin` (`updated_at`) in `backend/app/core/models.py` (ADR-0011). Cross-cutting infrastructure lives in `backend/app/core/`:

- `effects.py` — the typed effect seam (ADR-0007).
- `time.py` — the user-local clock (ADR-0008).
- `pending.py` — the shared `PendingStore` (ADR-0022).
- `owner_scoped.py` — generic CRUD/window persistence for owned, date-stamped rows; an optional `EffectResource` makes each write declare its own staleness.
- `resource_router.py::owned_resource_router` — builds the standard list/create/get/update/delete routes for an `OwnerScopedResource` from one line of configuration (schemas, path, effect), so log routers keep exact paths and shapes without restating the get/404/commit dance (ADR-0021). Sleep, events, audit, mental and nutrition log routers all mount it; custom routes stay hand-written.
- `cross_domain_reads.py` — the one explicit seam for cross-domain reads, depending only on leaf models/helpers so the domain import graph stays acyclic (ADR-0020).
- `email.py` — the outbound email seam (SMTP, or a dev `.eml` outbox) used by the temporary-password reset flow (ADR-0036).

Database, auth, logging, and the in-process scheduler also live under `core/`.

Each domain keeps its own README describing current behavior; see `backend/app/domains/planner/README.md` for the pattern.

## AI stack

- **LLM abstraction:** one `LLMClient` protocol (`backend/app/ai/llm.py`, ADR-0010) with `LiteLLMClient` as the production adapter and `get_llm_client(model)` as the settings-reading factory; tests satisfy it with a fake. `complete()` returns structured outputs (with one JSON repair), `stream_chat()` streams a turn's text and tool calls, and `complete_tool_call()` is the one-shot non-streaming tool-call seam behind the two parses (ADR-0047). Nested model calls resolve through `CapabilityContext.llm(alias)` — the trust spine injects the factory — so a Capability never constructs its own adapter (ADR-0010 amendment). Model aliases `extraction_model` / `planning_model` / `simple_model` all default to `llm_model` (`backend/app/config.py`).
- **Structured outputs:** Pydantic models validated at the boundary; repair retries in the client. Same-shaped prompt wrappers run through one `LLMTask[Input, Output]` (`ai/runner.py`, ADR-0014). The two parses that produce a Capability's input shape — quick-add task parse (`tasks.create`) and the filter bar (`tasks.list`) — instead go through `ai/parse_tools.py`: one tool call filled from the sentence, the Capability's own schema as the shape authority, no execution, exactly one repair and a structured-output fallback (ADR-0047). The Assistant's turn loop is untouched.
- **LLM call telemetry (#304):** `ai/telemetry.py` — `llm_call_scope(purpose, turn_id/step_index, user/conversation/message, session | sink)` is the enable switch and carries the caller's transaction; `LiteLLMClient.complete` / `complete_tool_call` / `stream_chat` each write exactly one `ai_llm_calls` row (success **or** failure) from LiteLLM's reported usage (NULL when absent, never guessed) plus a monotonic timer, and never store prompt/response content. A call outside a scope writes nothing — telemetry must not open a second SQLite writer from inside a caller's transaction — so call sites opt in incrementally; the Assistant turn is instrumented per model step (`assistant_turn`, `step_index`, turn ids), and streaming asks providers for a usage chunk so a turn's tokens are real. Rows are kept 90 days and purged daily through the core retention seam (`purge_old_llm_calls`, ADR-0025). Schema and the core-admission policy are recorded in the ADR-0043 addendum.
- **Tool-selection eval (#304):** `backend/scripts/eval/tool_selection.py` over the sanitized seed `backend/tests/evals/tool_selection_seed.jsonl` (44 asks derived from the production conversation snapshot and its `limitations` table, all personal data stripped). Offline (default, no network) validates the seed and reports step-one coverage — *core* / *loadable via search* / *missing* — so a bad expectation or a registry rename fails loudly. `--live` (gated by `JARVIS_EVAL_LIVE=1`, not CI, costs real tokens) runs the real model through exactly the exposure a turn gets and reports hit@1 / hit@loaded / no-match with latency and tokens. `make eval-tools` runs the offline report; core additions and budget raises must cite its results or telemetry (ADR-0043 addendum).
- **Undo protocol:** `ai/serialization.py` owns `jsonable`, `snapshot`, and `restore_input_model`, deriving a hidden `*.restore` Capability from a model's own columns rather than retyping the field set per write (ADR-0009).
- **Orchestration:** none beyond the hand-rolled loop — no LangGraph or framework magic. Revisit only if orchestration becomes a genuinely graph-shaped, durable workflow (ADR-0003).
- **AI services:** the typed extraction pipeline (`ai/extraction_pipeline.py` + `ai/extraction_items.py`) — the Journal/fitness capture-and-review extractor, not the canonical write path (ADR-0051); no engine object, no per-domain extractor fan-out, and no second dedupe judge — the week planner (`ai/week_planner.py`, behind the tasks `/plan-week` endpoint — a separate feature), and the feedback→learning extractor. Day-plan generation is **deterministic**: the board→Planner handoff is the planner domain's own `POST /api/planner/suggest` packer (`domains/planner/suggest.py`), which reads the day, packs tasks in the user's order from the current time, and never calls a model.

## Frozen seams

The refactor froze every cross-cutting interface behind one named seam. Contracts are append-only: changing one requires a new ADR.

| Seam | Where | ADR |
| --- | --- | --- |
| Effect tokens | `core/effects.py` — `EffectResource` (26 tokens) + `write_effect`; wire format `resource:identity` | 0007 |
| User-local clock | `core/time.py` — `today` / `now` / `day_bounds` / `week_bounds`; an optional `CapabilityContext.today` carries the turn's user-local date | 0008 |
| Generated undo snapshots | `ai/serialization.py` — `jsonable`, `snapshot`, `restorable_fields`, `restore_input_model` | 0009 |
| LLM access | `ai/llm.py` — `LLMClient` protocol (`complete` / `complete_tool_call` / `stream` / `stream_chat`), `LiteLLMClient`, `get_llm_client()` | 0010 |
| LLM call telemetry | `ai/telemetry.py` — `llm_call_scope`, `record_llm_call`, `purge_old_llm_calls`; one `ai_llm_calls` row per call, no content | 0043 addendum |
| Tool-shaped parse | `ai/parse_tools.py` — `ToolShape[T]`, `build_tool_shape`, `parse_with_tool`; the Capability schema is the shape authority and nothing executes | 0047 |
| Owned-row model base | `core/models.py` — `OwnedBase` + `TimestampMixin` | 0011 |
| Capability metadata | `ai/capabilities/contract.py` — `Capability` (permission scope, `hidden`, `core`); duplicate-name guard; view specs in `views.py` | 0012, 0041, 0049 |
| View Component host | `viewComponents/ViewComponentHost.tsx`, `ViewComponentAffordances`; the write lifecycle in `hooks/useViewActionInvoker.ts::run` | 0013 |
| View payload schemas | `ai/capabilities/views.py` — `ViewComponentSpec.params_schema` validated in `render()` for every emission and `view.show` | 0012 amendment |
| Structured LLM calls | `ai/runner.py` — `LLMTask[Input, Output]` | 0014 |
| Turn policies | `ai/assistant.py` — `ClaimCorrection`, `LimitationCapture`, `ViewDedup`, `confirmation_view`, `persist_turn` | 0015 |
| Cross-domain reads | `core/cross_domain_reads.py` | 0020 |
| Owned-resource routers | `core/resource_router.py::owned_resource_router` over `core/owner_scoped.py` | 0021 |
| Pending actions | `core/pending.py::PendingStore` (Conversation) | 0022 |
| Typed query keys | `frontend/src/lib/queryKeys.ts`; `lib/effects.ts` maps resources to those keys | 0005 amendment |
| Task status/presentation | `frontend/src/lib/taskStatus.ts` + `taskPresentation.ts` (single source for the four task renderers) | — |
| Task-filter state | `frontend/src/hooks/useTaskFilterState.ts` + `lib/taskFilterUrl.ts` (the URL ⇄ Task Filter codec) | 0024 |
| Planner slot rules | `frontend/src/lib/slotStatus.ts` + `lib/plannerSlots.ts` (one legality table and one wall clock for every planner renderer) | — |
| Effects reconciliation | `frontend/src/api/client.ts` — `awaitReconciled` / `effectsSettled`; typed `EFFECT_RESOURCES` in `lib/effects.ts`, pinned from both lanes (`backend/tests/test_effects_contract.py` reads the TS map) | 0005 amendment |
| Task writes | `ai/capabilities/task_writes.py` — `TASK_WRITE_RULES` + `task_write`; `ai/serialization.py::snapshot_touched` | 0009 |
| Task creation | `domains/tasks/creation.py` — `create_task_request` (the one ADR-0039 duplicate question **and** its open-gates/completed-informs policy, the one `apply_task_action` create dispatch, and `creation_undo`) used by REST, the Assistant, the extraction/fitness materializer and the Android device route; the judge runs on `Settings.task_similarity_model` and is measured under the `task_similarity` telemetry purpose | 0039, 0051 |
| Plannable day read | `domains/tasks/service.py::plannable_tasks` — the one OR-shaped day read (the documented ADR-0024 named-read exception) | 0024 |
| Session pairing | `domains/wellbeing/sessions.py` — `group_sessions` / `session_seconds` / `source_label` | 0020 |
| View Component contract | `ai/capabilities/views.py` — `VIEW_COMPONENTS` + `render()`; backend↔web contract parity (ids, titles, forms, fills, action→Capability) pinned by `backend/tests/test_view_component_ids.py` | 0012 amendment |
| Date-in-URL codec | `frontend/src/lib/dateParam.ts` + `hooks/useDateParam.ts` (the `?date` codec; pages declare only their future-date policy) | — |
| HTTP error adapter | `frontend/src/api/errors.ts` — `normalizeApiError` / `apiErrorOf`; the axios interceptor attaches the normalized failure | — |
| Per-resource HTTP client | `frontend/src/api/resource.ts` — `defineResource` over the axios instance (the client half of ADR-0021) | 0021 |
| Suggested-plan layer | `frontend/src/components/SuggestedPlanLayer.tsx` — one slot for `TimeGrid` (visibility, hover, accept/reject) | — |
| Media queries | `frontend/src/ui/useMediaQuery.ts` — the design system's breakpoints and the only `matchMedia` subscription | — |
| React Query task board | `frontend/src/hooks/useBoardTasks.ts` — `useQuery(queryKeys.tasks.board())`; refreshed only by the `tasks` effect | 0005 |

## Input surfaces

| Surface | Status | Path |
| --- | --- | --- |
| Conversation (web) | Primary, shipped | `domains/conversation/`, `ai/assistant.py` |
| Journal | Active; capture-and-review via extraction (not the canonical write path, ADR-0051) | `domains/journal/service.py` |
| Android wellbeing app | Shipped (App Distribution / Play AAB) | `mobile/android-wellbeing-app/` |
| Chrome extension | Shipped (MV3, sideload) | `extension/` |
| Health Connect (Android) | Active | `domains/health_connect/` |
| Notifications | Active: web push + FCM | `domains/notifications/` |

`input_sources` (`core/models.py`) is the Journal's own entry storage and the provenance link every materialized record points back to (`source_id`/`source_journal_id`). It is not a canonical write path: extracted items are staged as suggestions and materialized through the owning domain's service (ADR-0051). Phase B of #311 **explicitly retained** the table rather than migrating or dropping it — it holds historical journal entries and every derived record's provenance, so dropping it would be a destructive migration; the retention decision, with its follow-up ticket, is recorded in the ADR-0051 addendum.

Journal auto-writes are receipted. One owned `extraction_receipts` row
(``domains/journal/models.py``) is written per extraction run that materialized
records; the journal read exposes it as `auto_added` and
`POST /api/journal/receipts/{id}/undo` reverses those rows through the owning
domain services. The receipt lists the created records only, counts the pending
suggestions the same run staged (it never resolves them), and reports per-item
undo outcomes honestly, keeping work the user has since edited or completed. The
Assistant's trust spine (ADR-0026) stays the undo path for Capability writes;
this covers the separate extraction materializer, which has no trust record.
Created-task undo inside that path is the one derived by the tasks creation
service (`domains/tasks/creation.py::creation_undo`), not a second mapping.

## Deployment and CI/CD

- **Target:** an Azure free-account VM in `southindia` (`deploy/azure/`) running a Docker container under **systemd** (`deploy/azure/vm/jarvis.service`), reverse-proxied by **Caddy** with automatic TLS (`jarvis-assist.help`). SQLite lives on a separate data disk (`/mnt/data/jarvis.db`), backed up daily to GCS; secrets are held in GCP Secret Manager and pushed to the VM with `make azure-env-push`. See `docs/adr/0048-production-on-azure-free-tier-with-gcp-staging.md`.
- **Staging:** a second Docker Compose project on the GCP `e2-micro` VM that hosted production before the cutover (`jarvis-staging.service`, port 8001, `staging.jarvis-assist.help`, SQLite at `/mnt/data/staging/jarvis.db`), with a derived `JWT_SECRET` and a 480 MB memory cap. It shares the VM to keep the environment at $0/month — see `docs/adr/0033-staging-environment-on-the-production-vm.md`.
- **Image:** multi-stage `Dockerfile` — build the frontend to `static/`, run Python 3.12, `alembic upgrade head && uvicorn`. Dependencies install from `backend/uv.lock` with `uv sync --locked` (the same lock CI uses), so an image cannot silently resolve a dependency version CI never tested; the build fails if the lock drifts from `pyproject.toml`.
- **CI:** `.github/workflows/ci.yml` — path-filtered backend ruff + pytest (4 shards, split by `tests/conftest.py`) and frontend lint + build plus vitest (3 shards), all parallel jobs; on a main push the deploy image builds alongside them and is deleted if the checks fail. A newer push to the same ref cancels the run in progress.
- **Deploy (staging):** `.github/workflows/deploy-staging.yml` — on main-CI success (skipped when main has already moved on), reuse the `sha-<sha>` image CI built and move `staging`, prune unused images and restart the staging unit over IAP SSH, smoke-test `/api/health`, then run the Playwright journeys (`e2e-staging.yml`) as a job.
- **Deploy (production):** `.github/workflows/deploy-prod.yml` — on `web-v*` tag pushes only, promote the image staging already built (no rebuild), restart `jarvis.service`, smoke-test, then prune. A tag-only WIF provider makes branch-triggered production deploys impossible at the credential layer.
- **Infra:** Terraform under `deploy/azure/` (production) and `deploy/terraform/` (GCP: staging VM, registry, secrets, buckets). Local operations run through `make` targets and `deploy/scripts/`; unprefixed targets reach production, `staging-*` the GCP VM.
- See `docs/runbook/deployment.md` for the operational detail.

## Historical notes

- The **Companion Rail** (`frontend/src/widgets/`, `components/CompanionRail.tsx`) was deleted in the refactor (ADR-0017); the Conversation and Side Panel replaced it. Read-only aggregations survive as View Components; the backend Widgets (ADR-0016) were deleted in #578.
- The **legacy `ExtractionEngine` + second dedupe judge** were deleted in phase B of #311 (ADR-0051 addendum). What remains is the typed capture-and-review pipeline described above; historical data in `input_sources` is retained and readable.
