# Finance is a Jarvis domain

## Context

The owner wants money in Jarvis: expenses captured from phone messages and enriched from Gmail,
grouped under heads, with "I paid ₹6,000 but only ₹2,000 is mine" recorded honestly, planned-vs-actual
costs carried by tasks, and one trustworthy number for what is left after bills and plans. Card-reward
guidance and wealth tracking are later. A personal assistant that coaches decisions without knowing
the owner's money is missing a large part of the context it is meant to reason from.

The repo has no money code: no amount or currency column, no expense, bill or budget model, no MCP
client, and no Gmail read integration. Finance is a green-field vertical slice, not a retrofit.

The constraints are the product's own: one owner; a FastAPI + async SQLAlchemy + SQLite monolith
(~33 domains) deployed as one Docker container on a GCP e2-micro (~1 GB, with staging sharing the VM
under a 480 MB cap); an in-process scheduler; daily GCS backups; a hard Assistant tool-surface
budget ([ADR-0042](0042-harden-tool-surface.md),
[ADR-0043](0043-client-executed-tool-discovery.md)); and a trust spine that makes writes
confirmable, undoable and audited
([ADR-0026](0026-destructive-actions-are-confirmed-not-gated.md),
[ADR-0009](0009-generated-undo-snapshots.md), [ADR-0022](0022-unified-pending-store.md)).
Finance reads must be available inside a turn, in the same snapshot as tasks and goals, or the
Assistant cannot answer "can I afford this?" honestly.

The obvious alternative — a separate finance app connected over MCP — was researched on 2026-10-30 and
rejected. Real finance MCP servers ship 56–84 tools; one measured 84 tools at 108 KB (about 29k tokens)
on `tools/list`, larger than Jarvis's entire visible catalog and roughly 5.6× its core budget, so MCP
would import a tool-surface problem rather than solve one. Jarvis has no MCP client; consuming one is an
ADR-sized seam (async discovery, JSON-Schema-to-Capability mapping, per-tool permission classification,
no `UndoSpec`) that bypasses the trust spine, adds no transactional consistency for task cost ↔
transaction ↔ Available, and requires a second auth/backup/CI/observability surface on a 1 GB box. The
pinned LiteLLM version exists partly because newer LiteLLM imports its MCP handler. Actual Budget has no
HTTP API (only a Node client that syncs a local budget copy) and its envelope model does not represent
task-attached planned/actual costs; Firefly III is a whole PHP app plus database under AGPL. Open source
is useful for shape, not as a sidecar: Actual Budget's split/reconciliation/rules ideas (MIT), the
Splitwise/Spliit payer-and-share shape, beancount importers' identify → extract → dedupe contract, and
India bank-SMS parser rule profiles.

## Decision

**Finance is a native Jarvis domain** (`backend/app/domains/finance/`), built around one new primitive —
the **Expense** — and reuses the repo's existing seams rather than adding infrastructure.

- An Expense stores the **total paid** and the owner's **My share**. Only My share feeds spending,
  trends and a task's Actual cost — Available is a balance-and-obligations read, so logging an Expense
  does not move it until the account balance is updated. There is no receivable, person, group or
  settle-up model; the amount coming back is a plain note. The owner explicitly rejected
  Splitwise-style functionality.
- Accounts are **bank or credit_card only**. Cash is not tracked; Money on hand is the sum of bank
  balances and a credit card's balance is its outstanding. Manual cash expenses are recorded but do not
  move Available.
- **Heads** are the owner's own expense categories. **One-off** is a flag on an Expense so trends can
  separate irregular spending from the regular baseline.
- **Available** is one derived, itemised read for the window from today to the next payday: money on
  hand − card dues − bills due − dated planned task costs − buffer. Expected salary and money coming
  back are never added; a negative number is shown honestly.
- **Task money rides on tasks**: finance owns an optional planned amount per task, and Actual cost is
  derived from linked Expenses at My share. The tasks domain gains no money columns, and dated open
  plans count in Available.
- **Bills** are declared known outflows (subscriptions, EMIs, insurance); rent may instead ride a
  recurring task's planned cost.
- Money is a top-level Workspace page plus a discoverable Assistant namespace (`finance.*`) — not a new
  app, mode or parallel navigation tree.
- The domain reuses the owned-row base ([ADR-0011](0011-one-owned-row-base.md)), the typed effect
  seam ([ADR-0007](0007-typed-effect-resource-seam.md)), the capability registry, discovery and
  coverage contract ([ADR-0041](0041-expose-full-capability-catalog.md),
  [ADR-0042](0042-harden-tool-surface.md), [ADR-0043](0043-client-executed-tool-discovery.md),
  [ADR-0049](0049-capability-core-surface.md)), View Components, the cross-domain read seam
  ([ADR-0020](0020-cross-domain-read-seam.md)) for task reads, the user-local clock
  ([ADR-0008](0008-user-local-clock-contract.md)), and — for later capture — the in-process
  scheduler and the capture-and-review precedent.
- **No separate app, no MCP bridge, no OSS sidecar in v1.**

## Rejected alternatives

- **Separate finance app + MCP bridge.** It ships two new things (the service and the bridge), imports a
  7k–29k-token foreign tool catalog into a budgeted surface, rebuilds write classification outside the
  trust spine, and still needs the Jarvis-side task-cost, my-share and Available semantics. It buys no
  atomicity and costs a second deploy/backup/auth surface on a VM with no headroom.
- **Adopt Actual Budget or Firefly III as the ledger.** Actual has no HTTP API and therefore needs a Node
  sidecar plus a synced local copy, and its envelope model does not model task-attached costs. Firefly is
  a full app and database (AGPL) with its own users and, in its MCP wrapper, a second orchestrator
  against [ADR-0002](0002-single-orchestrator-agent.md). Neither models what the owner asked for,
  so both still need the Jarvis-side work.
- **Money columns on `tasks`.** The tasks domain owns time and lifecycle; finance owns money. Cross-domain
  writes are forbidden, the 30-day task purge must not cascade away finance history, and "actual cost" is
  derived from linked Expenses — a finance-owned budget row keyed by a detached task id keeps one writer.
- **A receivables/people/settlement ledger.** The owner asked only to record that part of a payment is
  not theirs. Splitwise behaviour is out of scope, and the difference stays a plain note.
- **Envelope budgeting.** Not requested. It adds targets, rollovers and pacing and creates a second answer
  to "what can I spend?", competing with Available.
- **Building the separate service now.** Strictly more operations for the same feature set.

## Consequences

- **One operating surface.** Same image, CI, migrations, secrets, SQLite file, GCS backup, logs and
  scheduler; finance rows are owner-scoped like health and journal.
- **In-turn finance reads.** Capabilities run in-process against the same snapshot, so "what's available?"
  and "can I afford this?" are ordinary reads and View Components; the tool-surface budget, discovery and
  trust/audit rules apply, and finance tools are discoverable rather than core.
- **Consistency is free.** A task's planned cost, its linked Expense and the task's Actual cost move in
  one SQLite transaction with one undo — no outbox or reconciliation between stores.
- **The monolith grows.** Finance adds a domain README, a coverage decision, an effect token, View
  Components, a frontend page and a nav entry; the "powerful but simple" rule applies — no second noun for
  a concept that already has one.
- **v1 limits are explicit.** No bank auto-sync, no offline/local-first ledger, no envelope budgets, no
  card-reward guidance, no wealth/net worth, and no PDF/statement or Account Aggregator import. Capture is
  manual and Assistant-first; evidence-first Android capture arrives with #331 under
  [ADR-0055](0055-money-capture-is-evidence-first-and-human-reviewed.md), and Gmail is deferred
  (ADR-0055 addendum #1).
- **Extraction stays open.** Move finance to its own service only when a trigger fires: multi-user or
  household use; measured performance contention; offline/local-first becomes a requirement; finance must
  stand alone outside Jarvis; isolation or compliance demands it; or real bank auto-sync is needed. Then
  move the tables behind a typed REST seam (the `wellbeing.summary()` pattern) and keep the Assistant
  capabilities. Add MCP only if external AI hosts must call finance — and then expose Jarvis as a server
  rather than consuming one.
- **Privacy.** Financial history lives in the same owner-scoped database and backup as the rest of the
  product; raw capture evidence has its own encryption and retention rule
  ([ADR-0055](0055-money-capture-is-evidence-first-and-human-reviewed.md)).

## Status

Accepted 2026-10-30.
