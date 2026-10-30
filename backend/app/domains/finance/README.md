# Finance domain

Money is the owner's personal ledger and the one trustworthy answer to "how much can I spend before
payday?". This README is the living record of what the domain does; update it when behaviour changes.
The architecture and capture decisions are [ADR-0054](../../../../docs/adr/0054-finance-is-a-jarvis-domain.md)
and [ADR-0055](../../../../docs/adr/0055-money-capture-is-evidence-first-and-human-reviewed.md).

## Files

- `models.py` — `FinanceAccount` (bank money on hand or credit-card dues), `FinanceHead` (an
  owner-defined spending Head), `FinanceTransaction` (the Expense primitive and the only ledger row),
  `FinanceTaskBudget` (the optional Planned cost of a task), `FinanceBill` (a known upcoming charge) and
  `FinanceSettings` (payday day + buffer). Constants for the allowed vocabularies and the eight default
  Heads live here too.
- `windows.py` — pure date arithmetic: the payday window (strictly after the user-local today, clamped
  to month length), month spans and a Bill's one occurrence inside the window. No DB and no clock, so
  every boundary is unit-tested on its own.
- `money.py` — the one rupee ⇄ paise conversion (integer minor units) and Indian-grouped formatting for
  Assistant prose.
- `schemas.py` — Pydantic wire models and serializers (amounts on the wire are paise; the Assistant
  capability layer accepts rupees and converts once).
- `service.py` — every read and write: accounts, Heads (lazy seed), Expenses (My share, One-off,
  refunds, soft delete/restore), Bills, settings, spending/trends and the itemised Available read. All
  task access goes through `core/cross_domain_reads.py`; finance never imports a tasks service.
- `router.py` — the owner-scoped HTTP surface at `/api/finance`.
- Capabilities live beside the other Assistant surfaces in `backend/app/ai/capabilities/finance.py`;
  View Component specs for `finance.overview` and `finance.trends` are in
  `backend/app/ai/capabilities/views.py`.

## The ledger contract

- **An Expense stores the total paid and My share.** `amount_minor` is the whole bill;
  `my_share_minor` is the owner's part and defaults to it. Spending, trends and Actual cost aggregate
  **My share only** — paying ₹6,000 for a ₹2,000 dinner counts ₹2,000. There is no receivable, person,
  group or settlement record: the amount coming back is a plain note.
- **Refunds reduce spending** (`direction=refund` contributes negatively); **income and transfers
  never count** as spending but are recorded so future reconciliation can use them.
- **One-off** is a flag, not a category: trends can separate irregular spends from the regular baseline.
- **Deletion is soft** (`deleted_at`); soft-deleted rows leave every read and can be restored.
- **Amounts are integer minor units (paise)**; dates are the owner's local dates (`core/time.py`,
  ADR-0008). No floating point enters the ledger.
- **`external_ref` is the capture idempotency key**, unique per owner + source when present; manual
  rows leave it NULL.

## Available

One read returns the number **and** the rows that explain it:

```
window            = start (user-local today) → next payday strictly after today
money_on_hand     = Σ bank balances
card_dues         = Σ credit-card balances (outstanding)
bills_due         = Σ one occurrence of each active Bill inside the window (overdue included;
                    a monthly Bill rolls to its next occurrence)
planned_task_costs= Σ Planned cost of open tasks whose scheduled/due date is at or before window end
buffer            = owner setting (default ₹10,000)
available         = money_on_hand − card_dues − bills_due − planned_task_costs − buffer
```

Expected salary and money coming back are never added; a negative number is reported honestly. The
payday day (default 29) and buffer are per-owner settings, never hard-coded in the read. Undated tasks
and resolved tasks never reserve money; a Planned cost outside the window does not count.
`GET /api/finance/overview?as_of=YYYY-MM-DD` accepts a test/preview override for the local day.

## Task money (finance-owned, detached)

- `finance_task_budgets` holds an optional Planned cost per task, unique per owner + `task_id`.
- `task_id` is a **plain indexed string with no foreign key** on purpose: the tasks domain's 30-day
  purge hard-deletes rows and must not cascade financial history away (ADR-0054). The tasks domain
  gains no money columns.
- Actual cost = the sum of linked Expenses at My share, minus refunds; variance is Actual − Planned.
- Available reads open, dated tasks through `core/cross_domain_reads.open_tasks_dated_through`; a task
  that is done/skipped, soft-deleted, undated or dated beyond the window reserves nothing.
- `PUT /api/finance/tasks/{task_id}/budget` with `planned_minor: null` clears the plan (the row is
  deleted) while leaving Actual cost intact.

## Assistant surface

All discoverable (none core; ADR-0042/0043/0049), all trust-routed, all writes undoable:

- `finance.summary` (read) — the itemised Available read; emits the `finance.overview` View.
- `finance.list_transactions` (read) — filtered Expenses/refunds/transfers plus the net total.
- `finance.log_expense` (write) — total paid, My share, Head (created inline when new), merchant, date,
  One-off, account and optional task link; re-renders Available; undo soft-deletes the row.
- `finance.update_expense` (write) — correct any of those fields; undo restores the prior values.
- `finance.set_task_cost` (write) — set or clear a task's Planned cost and read Actual/variance; undo
  restores the previous plan.
- Hidden undo adapters: `finance.delete_expense` and `finance.restore_expense` (never on the model's
  tool list).

## Endpoints (`/api/finance`, JWT, owner-scoped)

- `GET /overview` — Available + components + window + accounts + bills due + planned tasks + month spend.
- `GET|POST /accounts`, `PATCH /accounts/{id}` — bank/credit-card balances; archive rather than delete.
- `GET|POST /heads`, `PATCH /heads/{id}` — list (lazily seeds the eight defaults), rename, reorder,
  archive. Names are unique per owner, case-insensitively.
- `GET /transactions` — filters: `date_from`, `date_to`, `head_id`, `account_id`, `task_id`, `one_off`,
  `direction`, `q`, `limit`, `offset`; returns rows, count and the net total at My share.
- `POST|GET|PATCH /transactions/{id}`, `DELETE /transactions/{id}` (soft), `POST .../restore`.
- `GET /trends?months=6` — monthly totals + one-off split, the current month's by-Head split (including
  a "Not sorted yet" row) and current-month totals.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000); a GET never creates a row.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence.
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.

Every write emits the typed `finance` effect (`EffectResource.finance`); the client maps it to the
whole `["finance"]` query-key family.

## Behaviour and gotchas

- `list_heads` seeds Fuel, Groceries, Dining, Rent, Utilities, Shopping, Subscriptions and Car service
  lazily on first read. Seeding emits no effect token (the read already returns the fresh list).
- `GET /settings` returns defaults for an owner who has never saved settings rather than creating a
  row (the #297 concurrency lesson). `PUT /settings` creates/updates the row.
- A GET on `/heads` commits the first-time seed; every other read is pure.
- `update_expense` clamps My share to a lowered total so the amount invariant can never be broken, and
  refreshes the row after flush because `updated_at` is a server-side onupdate column.
- My share must be between zero and the total; income/transfer rows always use the whole amount.
- Head names are matched case-insensitively; a duplicate is a 400, not a silent second Head.
- Linking an Expense to a task that is not the owner's (or does not exist) is a 400; the task link is
  not required.
- `trends` anchors on the user-local current month; months with no spending still appear (zero), so the
  series cannot silently shift. A refunded One-off subtracts from both totals.
- The tasks purge must never be pointed at finance rows: the detached `task_id` is the contract.

## Frontend (T2)

The Money workspace (`/money`), `finance.overview`/`finance.trends` web components, the review strip
and the task Planned/Actual section are the T2/T4 tracer tickets; the backend marks both View
Components as pending on the web in `backend/tests/test_view_component_ids.py` until then. The effect
token and query-key family already exist (`frontend/src/lib/effects.ts`, `lib/queryKeys.ts`).

## Tests

- `backend/tests/domains/test_finance_windows.py` — payday/months/Bill-occurrence arithmetic.
- `backend/tests/domains/test_finance_service.py` — ledger semantics, Available components, trends,
  soft delete/restore, Heads, task budgets, the detached task id and the finance effect.
- `backend/tests/test_capabilities_finance.py` — registry/scopes, the itemised View, log/update/set-cost
  undo round-trips, filters and validation through the trust-routed capability seam.
- `backend/tests/domains/test_finance_router.py` — REST owner scoping, effects headers, status codes,
  settings/bills/task-budget surfaces and the `as_of` override.
- `backend/tests/domains/test_finance_migration.py` — up/down on a scratch DB, partial unique index and
  the no-FK task reference.
