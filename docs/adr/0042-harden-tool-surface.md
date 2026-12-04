# Harden and slim the Assistant tool surface

## Context

[ADR-0041](0041-expose-full-capability-catalog.md) deleted per-turn keyword routing, so every model
step of every Conversation turn now receives the full visible Capability catalog as function
definitions. Measured on `origin/main` `fda8bdf7` (2026-10-26), that catalog is **67 tools /
76,079 chars of serialized JSON** — roughly **20.6k tokens at ~3.7 chars/token**. A turn may take up
to `MAX_CAPABILITY_STEPS = 5` model steps, so tool definitions alone can cost up to ~380k chars
(~103k tokens) per turn. This is the largest fixed input cost of the product's primary interface,
paid on every request.

Production use is narrower than the catalog: `assistant_actions` records writes (not reads), and in
5+ weeks the Assistant used only ~15 distinct write capabilities — `tasks.create` 72, `notes.add` 22,
`planner.start_focus` 17, `planner.create_slot` 15, `nutrition.log_meal` 14,
`planner.complete_slot` 13, `planner.finish_focus` 11, `tasks.bulk_complete` 7, `tasks.complete` 5,
… The catalog should stay wide (selection safety is ADR-0041's point), but its per-tool definition
is far more expensive than the model needs: verbose prose, pydantic's human-facing schema keys, and
developer docstrings were all being paid for on every step.

Two coherence defects surfaced while measuring: the system prompt said "Prefer those over
`view__show`", and the `fitness.weight_trend` description said "do not also call view.show for it" —
both name a Capability (`view.show`) that is `hidden=True` and therefore never offered. The model was
being pointed at a tool it cannot call.

## Decision

**Keep the full visible catalog and make each definition cheaper.** Nothing is hidden, deleted, or
routed to save space (ADR-0041 stands). Three levers, in order of size:

1. **Transport-normalize the input schema** in `Capability.tool_definition()` (`_provider_schema` in
   `capabilities/contract.py`). The provider-facing JSON schema drops pydantic's human-facing
   `title` keys (410 of them), redundant `"default": null` entries on optional fields, and model
   docstrings (the schema root's and each `$defs` entry's `description`, which are notes for
   developers reading pydantic). This is not contract: the pydantic model still supplies the defaults
   and validates every argument, so parameter names, types, defaults, `required` lists, bounds,
   enums, formats and field descriptions behave identically. **−16,205 chars (−21.3%).**
2. **Diet the prose.** Every visible `Capability.description` and the verbose `Field(description=...)`
   strings were rewritten to the shortest form that keeps the action, the user vocabulary that
   selects it, permission/undo semantics, destructive confirmation behaviour, and the guidance a
   model needs to fill parameters. Top-level description prose went from 13,090 to 8,988 chars;
   parameter prose from 10,875 to 6,307. The edit removed 8,670 chars of prose and added ~1,800
   chars of new disambiguation and immediate/undoable guidance, a **net −6,881 chars**.
3. **Disambiguate overlapping tools** with one short clause each, using provider tool names so the
   prompt, the descriptions and the offered tools all agree (`tasks__update`, `planner__show_day`, …):
   - `tasks.complete` ↔ `planner.complete_slot`; `tasks.start` ↔ `planner.start_focus`;
   - `tasks.defer` ↔ `tasks.reschedule` ↔ `planner.update_slot`;
   - `notes.add` ↔ `journal.append`, `notes.search` ↔ `journal.append`;
   - each bulk verb ↔ its single-task counterpart (`tasks.bulk_*` operate on a filter, not an id).
4. **Fix prompt coherence.** The `ASSISTANT_SYSTEM_PROMPT` sentence now says to call the domain tools
   that render their own view directly, and the `fitness.weight_trend` description no longer names
   `view.show`. `view.show` stays hidden (ADR-0001/0041).
5. **Pin the win.** `tests/test_tool_surface_budget.py` fails if the serialized catalog exceeds
   **54,600 chars** (+3% headroom over the measured 52,969) and if the 30% hardening win is given
   back (*superseded by Addendum #12: the guard now measures per-turn cost*); `tests/test_assistant_prompt_coherence.py` fails if the prompt or any visible tool
   description names a tool that is not offered.

### Measurement (same script, same serializer, before → after)

| Metric | Before | After | Change |
| --- | --- | --- | --- |
| Visible tools | 67 | 67 | — |
| Serialized tool-definition JSON | 76,079 chars | 52,969 chars | **−30.38%** |
| Approx. tokens per model step | 20.6k | 14.3k | −6.2k |
| Approx. tokens per 5-step turn (definitions only) | ~103k | ~72k | −31k |

Top offenders before → after (chars): `tasks.create` 4,182 → 2,441; `tasks.bulk_update` 3,493 →
2,124; `tasks.list` 3,272 → 2,163; `planner.update_slot` 3,069 → 2,268;
`planner.create_slot` 2,990 → 2,113; `settings.update` 2,736 → 2,000; `tasks.update` 3,019 → 1,732;
`planner.create_focus_session` 2,303 → 1,508.

Tool count, permission scopes, output schemas, `UndoSpec`s, the trust/pending-confirmation path and
the View Component action allowlist in `capabilities/views.py` are unchanged. This is a description
and serialization change only.

## Rejected alternatives

- **Merge the write-scope bulk verbs** (`tasks.bulk_update`, `tasks.bulk_reschedule`,
  `tasks.bulk_defer`). Not genuinely clean: each is a first-class action in the View Components'
  shared `_BULK_TASK_ACTIONS` allowlist, in `frontend/src/viewComponents/index.ts`, and in
  `frontend/src/pages/Tasks.tsx`'s bulk bar (distinct action ids map to distinct Capability names);
  their shapes differ (`bulk_update` sets `set_*` values, `bulk_reschedule` requires a date,
  `bulk_defer` takes an optional date with a backlog fallback). A merged tool needs an action
  discriminator, changes parameter names/types, and would orphan in-flight pending actions and undo
  rows keyed by `capability_name` while rippling through the frontend action ids — all to save
  ~1.5k chars. Trimming was the cheaper, safer fix.
- **Merge `tasks.bulk_complete` into `tasks.bulk_update` via a status field.** Adds an enum field and
  a completed special case to an already-large schema, and the views expose Complete as its own
  button; net saving after the added semantics is near zero.
- **Merge destructive `tasks.bulk_delete` with a write verb.** It stages a confirmation and is the
  only bulk tool with a preview/`items` card; merging would put a destructive branch inside an
  auto-applying write and break the trust model (ADR-0002).
- **Hide rarely used tools** (board, reorder, delete-log variants) to save space. Hiding is permanent
  starvation for the user who asks for that action — the exact failure ADR-0041 removed.
- **Collapse nullable `anyOf` wrappers into `"type": ["string", "null"]`** (−~6.5k chars, the biggest
  remaining lever). Semantically identical JSON Schema, but it changes the schema dialect sent to
  DeepSeek via LiteLLM; a provider that rejects the shape breaks every tool call for a few KB. Kept
  the portable `anyOf` form.
- **Drop `format: date` / `date-time` annotations** (−~1.4k chars). `format` is the model's only
  signal that a string parameter is an ISO date; removing it trades argument reliability for bytes.
- **Drop bounds (`ge`/`le`, `min_length`/`max_length`).** Real argument guidance that the pydantic
  model validates; kept.
- **A generic dispatch/meta-tool.** A different agent design, not a description diet (also rejected in
  ADR-0041).

## Consequences

- Every model step of every turn sends 30% fewer tool-definition tokens, with no change in tool
  count, permissions, outputs, undo behaviour or view actions. The saving compounds with turn length
  (up to ~5 steps).
- Descriptions are terser for human readers too; the actionable parts live in the Capability
  description (where the model reads them) instead of in the pydantic docstrings that no longer
  ship per step.
- Adding a tool, or re-verbosing a definition, now hits a guard test: either trim elsewhere or raise
  `BUDGET_CHARS` deliberately (with a recorded reason; *superseded by Addendum #12*). The prompt/description coherence tests make a
  dangling hidden-tool reference a test failure rather than a silent quality regression.
- Hidden `view.show` remains hidden and resolvable for view actions; the prompt no longer mentions
  it.
- No domain README update: capability *behaviour* is unchanged (only prose and serialization), and
  `docs/architecture.md` is owned by a separate workstream. The decision lives here.
- Follow-up (inherited from ADR-0041): measure production per-turn tokens and latency after deploy;
  revisit tool selection or a context budget only if the slimmer surface is still a measured
  problem.

## Addendum (2026-10-27): the quota cadence adds two real user gestures

ADR-0045 added the quota cadence ("3 times a week, any day") to recurring tasks.
Two of its actions are genuinely new user gestures with no existing tool to ride
on: logging a quota completion ("I worked out") and editing the series' target /
cadence / stop when there is no occurrence row to address (a quota has none).
They ship as `tasks.log_quota` and `tasks.update_series` — small descriptions and
schemas, 2,178 chars together.

Measured after them: **55,962 chars** (26.4% below the 76,079 pre-hardening
surface; the same catalog without the two quota tools is 53,784). The per-tool
trimming win from this ADR is intact; the catalog is larger because the product
gained two gestures. Accordingly `BUDGET_CHARS` moves to **56,500** and the
regression floor is restated as **at least 25% below** the pre-hardening surface,
with the char budget remaining the binding guard. The alternative — hiding the
two tools and teaching the model to reuse `tasks.complete` / `tasks.update` —
was rejected: those take a task id a quota completion cannot supply, and a hidden
tool cannot serve a user's request.

## Addendum #2 (2026-10-27): the noise stripper was deleting a `title` property

Building the tool-shaped parse harness (ADR-0047) exposed a schema-correctness
defect in `_strip_schema_noise`: it dropped **every** dict key named `title`, not
just pydantic's human-facing `"title": "Title"` annotation. The guard ran at every
nesting level, so inside a `properties` mapping it deleted the **property named
`title`** and left the field in `required` — a malformed argument schema for every
Capability that takes a title (`tasks.create`, `tasks.update`, `goals.create`, …).
The Assistant had been sending those tools without describing their title field.

The fix distinguishes the two cases by value type: a `title` key whose value is a
string is the annotation (dropped); a `title` key whose value is a schema object is
a property name (kept, and its own annotation subtree is still cleaned). The
`default: null` rule and the root/`$defs` description popping are unchanged, and no
tool, capability, description or permission changed.

Fixing it restores the missing property schemas: the visible catalog measures
**56,681 chars** (+724 over the 55,957 measured after the quota addendum), still
25.5% below the 76,079 pre-hardening surface. `BUDGET_CHARS` moves to **57,000** and
the ≥25%-below floor still holds (with ~378 chars of headroom). A focused
regression test in `tests/test_tool_surface_budget.py` now pins both halves: the
`title` property survives in `tasks.create`'s definition, and no annotation key
named `title` with a string value remains anywhere in the serialized surface.

## Addendum #3 (2026-10-27): the learnings domain gets its Assistant surface

A production turn on 2026-10-27 asked to "save it as a learning" and got a Note in
a list named "Learning": the learnings domain had a page, journal extraction and
evidence, but no Capability, so the only save tool the model could call was
`notes.add`. The structural fix gives the domain three Capabilities —
`learnings.create` (core), `learnings.list` and `learnings.archive` — and points
`notes.add` and the system prompt at `learnings.create`.

They add 1,660 chars in total: 1,603 for the three learnings Capabilities and 57
for the one-line `notes.add` cross-reference. After the assistant-memory surface
(60,128 chars, #290) the visible catalog measures **61,788 chars**, 18.8% below
the 76,079 pre-hardening surface. `BUDGET_CHARS` moves to **62,000** (212 chars
of headroom) and the floor is restated as **at least 18% below** the pre-hardening
surface, with the char budget remaining the binding guard. The alternative —
keeping learnings out of the Assistant and teaching the model to file them as
notes — was rejected: a note is reference material and is not recallable as a
lesson.

## Addendum #4 (2026-10-28): the Journal and reflection reads (#301)

The Assistant could append to the Journal but could not read it, and could not
read any of the three reflections the product generates, so "what did I write
yesterday?" and "summarise last week" failed against data that exists (epic #299
finding #2). #301 adds five visible reads — `journal.read`, `journal.search`,
`reflections.daily`, `reflections.weekly`, `reflections.monthly` — with prose
(`text`) output and no View Component, so the surface is entirely tool
definitions.

Measured on the rebased main before this change: **61,558 chars / 75 visible
tools**. With the five reads: **64,244 chars / 80 tools**, a **+2,686-char
delta** (journal.read 712, journal.search 499, reflections.daily 436,
reflections.weekly 525, reflections.monthly 504). That is 15.6% below the 76,079
pre-hardening surface, so the floor is restated as **at least 15% below** and
carries the measured delta; `BUDGET_CHARS` moves to **64,500** (256 chars of
headroom) and stays the binding guard. There is no cheaper shape for this
surface: every read is a distinct user question the product already answers in
the UI, and each description is one sentence plus its schema.

## Addendum #5 (2026-10-28): the bell, Progress and health reads (#302)

The suggestion bell, Progress and Whole Health all show the user real data the
Assistant could not read: "what's waiting for me?", "how did this week go?" and
"how are my health issues?" failed. #302 adds three visible reads —
`suggestions.list`, `progress.summary` and `health.summary` — each with prose
(`text`) output, no View Component and no write.

Measured after #301: **64,244 chars / 80 visible tools**. With the three reads:
**65,485 chars / 83 tools**, a **+1,241-char delta** (suggestions.list 308,
progress.summary 623, health.summary 304). That is 13.9% below the 76,079
pre-hardening surface, so the floor is restated as **at least 13.4% below** (its
old value plus the measured delta) and `BUDGET_CHARS` moves to **65,750** (258
chars of headroom), still the binding guard. The reads are one-line descriptions
over existing domain reads; trimming them further would cost the user vocabulary
that selects the right tool.

## Addendum #6 (2026-10-28): the completed-duplicate context (#313)

The duplicate-policy refinement (#313, [ADR-0039](0039-show-similar-task-before-create.md) amendment)
tells the Assistant what to say when a create carried a same-intent task the user **completed**
recently: name the match and offer "Repeat it" / "Create new" without asking for a confirmation the
policy no longer needs. That is one added sentence in the `tasks.create` description; the schema is
unchanged.

Measured after #302: **65,485 chars / 83 visible tools**. With the refined description:
**65,743 chars / 83 tools**, a **+258-char delta**. The change is a real user-facing surface, not
prose for its own sake: without it the model either asks for the removed confirmation or silently
drops the match. `BUDGET_CHARS` moves to **66,000** (257 chars of headroom) and the floor is restated
as **at least 13% below** the pre-hardening surface (its old 13.4% restated with the measured delta),
so both guards move together and the budget stays the binding guard.

## Addendum #7 (2026-10-29): rail-native suggestion review

The bell suggestion review moved out of a modal and into the Conversation: the
Pane edits the staged suggestion directly over REST, while the Assistant gets the
chat half of the same review. Three visible write Capabilities are added —
`suggestions.update`, `suggestions.approve` and `suggestions.dismiss` — plus the
hidden `suggestions.restore` undo (hidden Capabilities are not on the model's tool
surface, so the restore costs the budget nothing). The update tool repeats the
`tasks.create` repeat-rule schema, which is most of its cost; there is no cheaper
typed shape that keeps one repeat vocabulary across create/edit.

Measured after #313: **65,743 chars / 83 visible tools**. With the three writes:
**69,381 chars / 86 tools**, a **+3,638-char delta** (suggestions.update 2,536,
suggestions.approve 600, suggestions.dismiss 502). That is 8.8% below the 76,079
pre-hardening surface, so the floor is restated as **at least 8% below** the
pre-hardening surface and `BUDGET_CHARS` moves to **69,650** (269 chars of
headroom), still the binding guard. The alternative — no chat write Capabilities,
modal-only edits — was rejected: the review's whole point is that the user can
say "make it repeat daily" in the rail before approving, and a Pane-only edit
would be a second surface for the same action.

## Addendum #8 (2026-10-30): the Note item / Comment annotation surface

[ADR-0053](0053-notes-are-items-comments-are-annotations.md) splits capture into
a Note List → Note (candidate item) → Comment (annotation) funnel, and gives the
Assistant the note-comment half: `notes.comments` (read) and `notes.comment`
(write), plus the hidden `notes.delete_comment` undo — hidden Capabilities are
not on the model's tool surface, so the undo costs the budget nothing. Each
visible tool is a one-line description over a small resolution schema (`note_id`,
or `title` + `list`, the same resolution semantics `notes.search` uses). The
capture-v3 steering also edits two existing definitions: `notes.add` now saves
one candidate/reference note per call, and `tasks.create` names its object as a
commitment and the weighing discussion as one decision task.

Measured 2026-10-30 on `feat/notes-comments-detail`: **69,596 chars / 86 visible
tools** before the change; **71,198 chars / 88 tools** after, a **+1,602-char
delta**. That is 6.4% below the 76,079 pre-hardening surface, so the floor is
restated as **at least 5.9% below** (its old 8% restated with the measured
delta) and `BUDGET_CHARS` moves to **71,550** (352 chars of headroom), still the
binding guard. Two adjacent one-line tools in the same namespace are the
cheapest honest shape: a read that cannot name the note cannot answer "what did
I write about this?", and a write is the user gesture ADR-0053 introduces; the
alternative — one polymorphic `notes.comments` tool with a mode argument — was
rejected because it puts a read/write branch inside one write-scoped schema and
loses the undo direction the trust spine keys on.

The empty-query manifest is one line per visible tool, so it grew by the same two
lines: `tests/test_tool_discovery.py`'s manifest token ceiling moves **2,200 →
2,300** (measured ~2,234 tokens, up ~34) and its pinned tool counts move
**85 → 87** listed / **68 → 70** non-core. Core + meta-tool tokens are unchanged
(≈5,234 against the 6,000 limit) because neither new tool is core.

## Addendum #9 (2026-10-30): the Money surface (#326)

A personal assistant that coaches decisions without seeing the owner's money is missing a large part
of the context it is meant to reason from, so
[ADR-0054](0054-finance-is-a-jarvis-domain.md) adds Money as a native domain with five visible tools:
`finance.summary` and `finance.list_transactions` (reads), plus `finance.log_expense`,
`finance.update_expense` and `finance.set_task_cost` (writes). The two hidden undo adapters —
`finance.delete_expense` and `finance.restore_expense` — are not on the model's tool surface and cost
the budget nothing. Each visible tool is the user gesture: ask what is available and why, find an
expense, log or correct one, and set or clear a task's planned cost. The payday window, the My-share
split and the clear-the-plan value are the semantics each schema must keep unambiguous, so they are
stated in the description rather than trimmed away.

Measured 2026-10-30 on `feat/finance-money`: **71,198 chars / 88 visible tools** before the change;
**75,019 chars / 93 tools** after, a **+3,821-char delta**. That is 1.4% below the 76,079
pre-hardening surface, so the floor is restated as **at least 1% below** (its old 5.9% restated with
the measured delta) and `BUDGET_CHARS` moves to **75,450** (431 chars of headroom) — but the hardening
floor (0.99 × 76,079 = 75,318) is now the guard that actually binds, so the char budget only tolerates
431 further chars. This addendum also **retires the 30% reduction promise** in the Decision: from here
the recorded promise is "at least 1% below the pre-hardening surface", and any further visible tool
surface must either trim equivalent prose or carry its own measured, recorded restatement. The
alternative — a separate finance service over MCP — was rejected in ADR-0054: a foreign finance
catalog ships 56–84 tools on `tools/list` and bypasses the trust spine.

The empty-query manifest grew by the same five lines: `tests/test_tool_discovery.py`'s manifest token
ceiling moves **2,300 → 2,420** (measured 2,370, up 136) and its pinned tool counts move **87 → 92**
listed / **70 → 75** non-core. Core + meta-tool tokens are unchanged (≈5,234 against the 6,000 limit)
because none of the Money tools is core.

## Addendum #10 (2026-10-31): focus-session task links (#335)

A user asked the Assistant to start a focus session with three named tasks; the core
`planner.start_focus` had no input, so the session started empty, and the model then invented a
45-minute window on a second `create_focus_session` call to attach the tasks instead. The fix is not
a new tool: the core gesture gains its missing parameter. `planner.start_focus` accepts optional
`task_ids` — the session starts with the work attached, and if one is already running the tasks are
added to it (never a second block). `StartFocusOutput` gains the linked task ids so the model can
report them; output schemas are not part of the counted tool surface. The three planner descriptions
were also reworded so the user's own words reach the lexical tool search: `start_focus` says a
running session takes the tasks, `planner.update_slot` names a running focus session (the incident's
search for *start focus session with tasks attached* ranked it 39th of 40, outside the six-result
limit), and `planner.create_focus_session` says never to invent a length or window. The session's
title and life area remain its own, so no other tool's input changed.

Measured 2026-10-31 on `fix/focus-session-task-linking`: **75,196 chars / 93 visible tools** before
the change; **75,302 chars / 93 tools** after, a **+106-char delta** (no tool added or removed; the
schema and prose were trimmed to the shortest form that keeps the guidance). That is still 1.02%
below the 76,079 pre-hardening surface, so the floor stays **at least 1% below** (75,318) and
`BUDGET_CHARS` stays at **75,450**; the measurement keeps **16 chars** of floor headroom and
**148 chars** of budget headroom. The alternative — making `planner.update_slot` core so the model
can name it — was rejected: it would be a 19th core tool (ADR-0049) for an edit gesture the core
start action can express in one call. The empty-query manifest is one line per tool and unchanged in
count; the three reworded planner one-liners fit the existing token ceiling, and core + meta-tool
tokens are unchanged because no core membership moved.

## Addendum #11 (2026-11-16): the richer Money ledger (#352)

Money moves from phone SMS to an AI-titled email ledger (spec #350): every row gets a title, a few
tags and a type that can now be `investment`, and the month reads as Spent · Invested · Came in ·
Moved between yours. The Assistant must answer "how much did I spend on fuel" and "how much did I
invest" from the same ledger and quote titles and tags, so the existing tools gain the fields — no
tool is added. `finance.list_transactions` filters by `tag` and the `investment` type;
`finance.log_expense` and `finance.update_expense` accept `title`, `tags` and the type
(`direction`) — `place` is set by capture and REST, not by the Assistant, to keep headroom; `finance.summary`'s description names the month's invested/income/moved so a lexical
tool search for "invest" finds it (its new `cash_flow` and label fields are output-only and not
counted). Payee rules deliberately get no tool: they are taught from a correction on the REST
surface (#357), never a second write the model must choose between.

The schemas were trimmed to the cheapest typed shape: the tag lists default to `[]` instead of a
nullable union, and two descriptions dropped clauses the new fields made redundant ("Shows the
updated Available", the row-shape aside); after review `place` was dropped from both write tools.
Measured 2026-11-16 on the T2 branch: **75,302 chars / 93 visible tools** before; **75,913 chars /
93 tools** after, a **+611-char delta**. That is 0.22% below the 76,079 pre-hardening surface, so the
floor is restated as **no larger than the pre-hardening surface** (factor 1.0 → 76,079) and
`BUDGET_CHARS` moves to **76,079** with it — both guards now bind at the same number, with **166
chars** of headroom. From here any further visible
surface (T7's "always for this payee" is planned as a REST action, not a tool) must trim equivalent
prose elsewhere or reopen this ADR; the original 30% promise is retired as Addendum #9 recorded.

## Addendum #12 (2026-11-19): the guard measures per-turn cost (#529)

Since ADR-0043 a turn pays the always-on core plus the `assistant__search_tools` meta-tool on every
step, plus only the tools it loads by search, capped at 40 definitions. The whole-catalog ceiling
(`BUDGET_CHARS`) therefore measured no turn's cost and only constrained authoring: the catalog stood
at 76,075–76,078 chars / 93 visible tools against 76,079, so the Money tickets (#519, #520) would have had
to trim already-trimmed descriptions to land.

`tests/test_tool_surface_budget.py` now pins:

- the core set (18 core Capabilities + meta-tool): 19,017 chars measured, `CORE_BUDGET_CHARS` 19,250;
- a per-domain allowance for the non-core visible tools, rule: measured rounded up to the next 100,
  plus 200. Finance is the exception at 6,700: 4,774 measured (after #522) + ~1,200 for the Bill write tool (#519)
  + ~450 for the value-link fields on `finance.update_expense` (#520) = 6,424, plus ~250 headroom;
  whoever lands those re-measures and records the new number;
- `MAX_TOOL_DEFINITIONS == 40`, unchanged.

**Re-measure, #519 (2026-11-19):** with `finance.set_bill` (1,202 chars) and the grown
`finance.summary` (#517), Finance measures 6,392 chars across 6 tools. That leaves 308 against the
6,700 allowance, short of the ~450 #520 needs, so Finance's allowance is raised to 7,100
(6,392 + ~450 for #520, plus ~250 headroom). Whoever lands #520 re-measures again.

**Re-measure, #520 (2026-11-19):** the value-link fields on `finance.update_expense`
(`value_from`, `value_amount`, `value_kind`) and the benefit rule on `finance.set_bill`
(`benefit_percent`, `benefit_payee`) take Finance to 7,014 chars across 6 tools (`update_expense`
1,948, `set_bill` 1,485): about 640 more than #519, over the ~450 earmark. Finance's allowance is
raised to 7,300 (7,014 plus ~250 headroom). No new tool; the ledger rides on `finance.summary`'s
`tracked_bills` (output only, not part of the tool definition).

**Re-measure, #542 (2026-11-23):** the rules for an expense paid for someone else ("for dad", a gift,
money sent to a relative, a relative repaying, "who was this for?") are carried by the finance tool
descriptions (`log_expense`, `update_expense`, `list_transactions` and the `note` / `query`
parameters), not the system prompt. After trimming, Finance measures 7,624 chars across 6 tools,
373 more than the 7,251 on `main`, so its allowance is raised from 7,400 to 7,900 (7,624 plus ~250
headroom). No new tool or parameter; `flow` stays off the schema.

**Re-measure, #558 (2026-12-04):** one new visible tool, `finance.set_salary` (one `amount`
parameter, 386 chars), for the owner correcting the salary Available's "after salary" learns from
the bank balance notices; its undo is the hidden `finance.restore_salary`. Card bills add no tool:
they are rows in `finance.summary`'s overview. Finance measures 8,068 chars across 7 tools, so its
allowance is raised from 7,900 to 8,300 (8,068 plus ~250 headroom).

**Re-measure, #557 (2026-12-04):** one new visible tool, `focus.week` (two optional enum
parameters, `period` and `when`; 437 chars), so the Assistant answers "how was my focus this week?"
from the same read as the Focus page. It is not core. It gets its own `focus` allowance of 700
(437 rounded up to 500, plus 200 headroom).

**Re-measure, #563 (2026-12-04):** one new visible tool, `finance.rename_account` (`account`, the
last four digits or the current name, and `name`), so the owner can say "call ••6148 my Millennia
card"; its undo is the hidden `finance.restore_account_name`. Finance measures 8,557 chars across 8
tools, so its allowance is raised from 8,300 to 8,800 (8,557 plus ~250 headroom).

The whole-catalog number is no longer guarded. This ADR's per-tool trimming conventions (no pydantic
titles, terse descriptions) still apply, and the title-annotation regression test stays. Spec #513
amendments; owner decision.
