# Finance domain

Money is the owner's personal ledger and the one trustworthy answer to "how much can I spend before
payday?". This README is the living record of what the domain does; update it when behaviour changes.
The architecture and capture decisions are [ADR-0054](../../../../docs/adr/0054-finance-is-a-jarvis-domain.md)
and [ADR-0055](../../../../docs/adr/0055-money-capture-is-evidence-first-and-human-reviewed.md).

## Files

- `models.py` — `FinanceAccount` (bank money on hand, credit-card dues or an investment platform),
  `FinanceHead` (an owner-defined spending Head), `FinanceTransaction` (the Expense primitive and the
  only ledger row), `FinanceTaskBudget` (the optional Planned cost of a task), `FinanceBill` (a known
  upcoming charge), `FinanceSettings` (payday day + buffer + the encrypted CAS passwords),
  `FinancePayeeRule` (what the owner taught Jarvis about one payee) and `FinanceHolding` (what the
  owner holds per the last CAS statement, #359). Constants for the allowed vocabularies, the spending directions, the
  tag limits and the fifteen default Heads live here too.
- `normalize.py` — pure text normalisers: `payee_match_key` (the **one** payee-rule key; the email
  pipeline and "always for this payee" reuse it), `normalize_tags` and `normalize_place`.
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
- `holdings.py` — the holdings snapshot (#359): per-scope replacement (`replace_snapshot`) and the
  de-duplicated read (`holdings_response`).
- `router.py` — the owner-scoped HTTP surface at `/api/finance`.
- `capture/` — the evidence-first, source-agnostic capture core (ADR-0055): `models.py` (import cursor,
  immutable source record, review candidate), `crypto.py` (Fernet/HKDF for raw bodies),
  `candidate.py` (the typed `ParsedCandidate`, deterministic Head suggestion, merchant key),
  `pipeline.py` (store → match → auto-post/stage via `ingest_parsed`; review accept/ignore),
  `service.py` (review read surface) and `router.py` (review + Gmail routes). Gmail (#353) adds
  `gmail_client.py` (the one Google boundary), `gmail_query.py` (the composed search and sender
  allowlist), `gmail_service.py` (connection lifecycle + bounded sync) and `evidence.py` (one message =
  one immutable source record). Phone and SMS capture were removed (#351); email is the only source.
  The email pipeline (#354) adds `extraction.py` (the model's strict schema and the delimited
  prompt), `amounts.py` (paise from Indian-formatted amounts; "is this amount stated in the body"),
  `trust.py` (the DKIM bank / platform / merchant allowlists), `verify.py` (the pure gate:
  `assess`), `processor.py` (the bounded pass: read → verify → resolve → book → persist),
  `anonymize.py` and `tools.py` (the owner's reparse / export-fixtures CLI). Holdings (#359) add
  `cas.py` (the CAS DKIM allowlist and scopes), `cas_pdf.py` (in-memory PDF decrypt + text),
  `cas_parser.py` (deterministic CAS text → holdings), `cas_import.py` (the bounded import
  pass and the write-only per-scope passwords) and `cas_tools.py` (`cas-check`, `cas-requeue`).
- Capabilities live beside the other Assistant surfaces in `backend/app/ai/capabilities/finance.py`;
  View Component specs for `finance.overview` and `finance.trends` are in
  `backend/app/ai/capabilities/views.py`.

## The ledger contract

- **An Expense stores the total paid and My share.** `amount_minor` is the whole bill;
  `my_share_minor` is the owner's part and defaults to it. Spending, trends and Actual cost aggregate
  **My share only** — paying ₹6,000 for a ₹2,000 dinner counts ₹2,000. There is no receivable, person,
  group or settlement record: the amount coming back is a plain note.
- **A row has one type** (`direction`): `expense`, `refund`, `income`, `transfer` (Moved between
  yours) or `investment`. **Only expenses and refunds are spending** — refunds subtract; income,
  transfers and investments never count in spending, trends, month spend or a task's Actual cost, and
  are never split (My share is the whole amount). Each has its own month figure instead.
- **An unanswered row counts nowhere.** A `needs_review` row's type is still a guess, so it is left
  out of Spent, Invested, Came in, Moved, trends and the overview's month spend until the owner
  answers; the month reports it as `needs_review_count` / `needs_review_minor` ("waiting on you").
  The list's `total_minor` leaves them out too unless the filter asks for them (`needs_review=true` /
  `status=needs_review`), so the list, the month and `finance.summary` agree; `total_count` still
  counts every matching row. A task's Actual cost still counts linked rows.
- **One-off** is a flag, not a category: trends can separate irregular spends from the regular baseline.
- **Titles, tags, places.** `title` is the human line the feed shows (the UI falls back to `merchant`).
  `tags` is a JSON list normalised to lower-kebab, de-duplicated, at most 8 tags of at most 40 chars;
  normalisation is Unicode-aware (letters, digits and combining marks in any script survive, so
  `café-run` and Telugu/Hindi tags keep their script) and trims rather than rejects, the same way for
  the owner, the Assistant and capture. A trip is just a tag (`vizag-trip`), not a separate record.
  `place` is a normalised city/locality, set by capture or REST (the Assistant's write tools do not
  take it, ADR-0042 addendum #11).
- **`counterparty`** is the payee/payer (for an investment, the platform). **`counter_account_id`** is
  the other own account of a transfer; it must be the owner's and differ from `account_id`.
- **Inline review.** A `needs_review` row may carry `review_question` and up to three
  `review_options` (`{label, patch}`). A one-tap answer may only reclassify the row: a patch may carry
  `direction`, `head_id`, `head`, `title`, `tags`, `counterparty`, `counter_account_id`, `place` and
  `one_off` — never money, the date, the account, the source identity, a task link, a note, the
  merchant or review state. It is validated as a `TransactionUpdate`, every reference must already
  be the owner's, and a Head named by `head` must already exist (a tap never creates a Head). It is
  stored with only the keys it sets. Answering is a PATCH with that patch plus `status: "posted"`. Posting
  **keeps** the question and options stored (the UI shows them only while the row needs review), and
  PATCH accepts `review_question`/`review_options`, so undoing an answer re-sends the prior status,
  fields and review state and restores the row exactly.
- **`user_edited`** is set when an owner edit (REST PATCH or `finance.update_expense`) actually
  **changes** the title, Head, tags, type, total or My share. Re-sending a current value (answering
  with the type the row already has), accepting a guess, review state, a note, a place, a
  counterparty or a task link never claims the row; an undo that restores those fields may leave it
  `user_edited`. Automated passes (receipt enrichment, rule re-apply, re-import) must never
  overwrite a `user_edited` row; automated callers pass `owner_edit=False` to `update_transaction`. A manual
  (`source=manual`) row is owner-authored by construction, so automated passes skip it too.
- **Deletion is soft** (`deleted_at`); soft-deleted rows leave every read and can be restored.
- **Amounts are integer minor units (paise)**; dates are the owner's local dates (`core/time.py`,
  ADR-0008). No floating point enters the ledger.
- **`external_ref` is the capture idempotency key**, unique per owner + source when present; manual
  rows leave it NULL.
- **Evidence.** A row's evidence is the source records linked to it by a capture candidate
  (`candidate.transaction_id`, booked or merged) or named by its `external_ref` on the same source;
  `evidence_count` on every row is that set's size. Only headers reach the wire, never bodies.
- **Accounts** may be `bank`, `credit_card` or `investment` (a platform; never part of Available).
  `discovered` marks an account Jarvis created from evidence; any owner PATCH other than archiving
  (or `{discovered: false}`) confirms it — archiving a discovered account is not a confirmation.
  `balance_as_of` is when the balance was last stated: creating an account with a balance, or an
  owner PATCH of the balance, stamps now unless the caller says otherwise.
- **Payee rules** (`finance_payee_rules`) map a normalised payee key to an optional Head, type, tags
  and title. `match_key` is always stored through `normalize.payee_match_key` and is unique per
  owner, so "RAZ*Swiggy Bangalore" and "swiggy@okhdfc" are the same rule (`swiggy`). A lone VPA keys
  on its whole local part, digits included (`paytm.d92533186@pty` → `paytm d92533186`), so QR
  merchants on one aggregator never share a rule; a name drops gateway/rail prefixes (`RAZ*`, `RSP*`,
  `UPI/`), handles, digit noise, trailing legal forms (including truncations such as `PRIV`,
  `PVT LT`, `PTE`; ordinary words like "Company" stay) and a trailing city/country. A string that
  is only noise (a bare or phone-number VPA, a handle, a city, an aggregator stub like "Paytm" or
  "PhonePe QR", fewer than three characters) has no key and is rejected. A racing duplicate is a
  400, not a 500. The key is normalised exactly once, on the way in. The email pipeline (#354) is
  the ingest consumer: it calls `find_payee_rule` (Head, type, tags, title) before any AI guess.
  **Rules are forward-looking**: deleting or editing one never touches past rows.
- **Always for this payee** (#357): `POST /transactions/{id}/rule` with optional body
  `{fields: ["head_id","direction","tags","title"]}` — the fields the owner actually corrected (the
  Money screen sends the changed subset; omitted means Head, type and tags, and the title is only
  learned when listed). It keys the row's counterparty (fallback merchant) through
  `payee_match_key` (400 if nothing identifying, or nothing to teach), creates or updates the owner's
  rule from the row's *current* values for those fields (an empty value never wipes what the rule
  knows), then re-applies the rule, all time, to the owner's other live rows of the same key that
  are not `user_edited`, without claiming them. A row's type is never moved across the
  inflow/outflow boundary (refund/income vs expense/investment/transfer; head and tags still apply),
  My share follows a type that is not expense/refund, and status is never changed: a row that was
  asking a question keeps asking, now with the fields filled in. Returns
  `{rule, applied_count, undo_token}`. The token is a `finance_rule_undos` row holding, per changed
  row and for the rule, the before and applied values; `POST /rules/undo/{token}` (204) reverts each
  field only while it still holds the applied value (so later edits or a newer application stay),
  deletes a rule the action created only if it is unchanged, skips rows the owner has edited since,
  never resurrects a deleted rule, expires after 24 hours, and is a 404 when unknown, used, expired
  or another owner's. Both writes emit the finance effect.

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

**Overdue Bills.** A monthly Bill whose occurrence has already passed is treated as paid for that
cycle: only its *next* occurrence is considered, and if that falls after the window the Bill
contributes nothing. A one-off Bill whose date has passed is still owed, so it is subtracted. v1 has
no per-occurrence "paid" flag, so this is the conservative-for-double-counting rule; mark a Bill
inactive (or delete it) once it is truly gone. The anchor rule for a monthly Bill always reapplies the
stored day-of-month (a 31st Bill is the 28th in February and the 31st again in March — never a drift
chain), and the payday window reapplies the configured payday day the same way after a clamp.

## Task money (finance-owned, detached)

- `finance_task_budgets` holds an optional Planned cost per task, unique per owner + `task_id`.
- `task_id` is a **plain indexed string with no foreign key** on purpose: the tasks domain's 30-day
  purge hard-deletes rows and must not cascade financial history away (ADR-0054). The tasks domain
  gains no money columns.
- Actual cost = the sum of linked Expenses at My share, minus refunds; variance is Actual − Planned.
- Available reads open, dated tasks through `core/cross_domain_reads.open_tasks_dated_through`; a task
  that is done/skipped, soft-deleted, undated or dated beyond the window reserves nothing.
- The task-budget read carries the ledger `currency` on the response and on every linked Expense;
  T4's Tasks money section renders minor units with it.
- `PUT /api/finance/tasks/{task_id}/budget` with `planned_minor: null` clears the plan (the row is
  deleted) while leaving Actual cost intact.

## Assistant surface

All discoverable (none core; ADR-0042/0043/0049), all trust-routed, all writes undoable:

- `finance.summary` (read) — the itemised Available read; emits the `finance.overview` View and, from
  the same ledger read, the `finance.trends` View (#328). Trends rides on the summary so the tool
  catalog stays small (ADR-0042/0043). An explicit `as_of` freezes both the
  Available window and the trends current month. Adds `available_label`, `window_label` and
  `month_spend_label` so the model quotes Indian-grouped prose instead of raw paise. It also carries
  the month cash flow (`cash_flow`, the same read as `GET /month`) with `invested_label`,
  `income_label` and `moved_label` (Spent is quoted once, as `month_spend_label`), so "how much did I
  invest" and "how much did I spend" come from the same ledger as the screen. Available never adds
  expected salary; the cash flow's income is money already received. It also carries `holdings`
  — a summary of the same read as `GET /holdings`: `as_of`, `total_value_minor`, `count`,
  `sources`, totals `by_kind` and the five largest (`top`), never the whole list — and
  `holdings_label` ("₹7,27,833.75 as of 31 Oct 2026", or null before any CAS was read), so "what
  do I hold" needs no second tool (#359; +29 chars of tool surface).
- `finance.list_transactions` (read) — filtered rows (by date, Head, `tag`, type incl. `investment`,
  account, one-off, text over title/merchant/counterparty/note) with `count` (page), `total_count`
  and `total_minor` across the filter, plus a formatted `total_label`. Rows carry `title`, `tags`,
  `place` and `counterparty` for the model to quote.
- `finance.log_expense` (write) — total paid, My share, Head (created inline when new), merchant,
  `title`, `tags`, the type (`direction`, default `expense`; `investment` books Invested with
  the merchant as the platform), date, One-off, account and optional task link; re-renders Available;
  undo soft-deletes the row.
- `finance.update_expense` (write) — correct any of those fields (a changed title/Head/tags/type/
  amount marks the row `user_edited`);
  undo restores the prior values, including My share when the type changed.
- Payee rules have no Assistant tool by design: they are taught from a correction ("always for this
  payee", #357), not a second write the model chooses.
- `finance.set_task_cost` (write) — set or clear a task's Planned cost and read Actual/variance; undo
  restores the previous plan.
- Hidden undo adapters: `finance.delete_expense` and `finance.restore_expense` (never on the model's
  tool list).
- **Money units:** every money argument in a Capability schema is documented and accepted **in
  rupees** and converted once through `money.rupees_to_minor` (grouping separators tolerated); storage,
  REST and the ledger are integer paise. Every read the model might quote carries a pre-formatted
  Indian-grouped label, so paise never leak into prose.

## Endpoints (`/api/finance`, JWT, owner-scoped)

- `GET /overview` — Available + components + window + accounts + bills due + planned tasks + month spend.
- `GET|POST /accounts`, `PATCH /accounts/{id}` — bank/credit-card/investment balances with
  `discovered` and `balance_as_of`; any PATCH confirms a discovered account; archive rather than delete.
- `GET|POST /heads`, `PATCH /heads/{id}` — list (lazily seeds the fifteen defaults), rename, reorder,
  archive. Names are unique per owner, case-insensitively.
- `GET /transactions` — filters: `date_from`, `date_to`, `month=YYYY-MM` (sugar for the two; an explicit
  bound wins), `head_id` (`none` = rows with no Head, the "Not sorted yet" bar), `account_id`,
  `task_id`, `one_off`, `direction` (one type or a comma-separated list, e.g. `expense,refund`; an
  unknown type is a 400), `status` (`posted` / `needs_review`), `needs_review=true` (alias of
  `status=needs_review`), `tag` (exact, normalised), `q` (title/merchant/counterparty/note), `limit`,
  `offset`. Ordered `occurred_on DESC, created_at DESC`, then insertion order newest first (SQLite
  `rowid`), so rows booked in the same second keep a stable order. Returns one page of rows plus
  `count` (this page), `total_count` (the whole filter) and `total_minor` (net spend across the whole
  filter at My share) — the totals are a separate aggregate query, never a sum of the fetched page.
- `POST|GET|PATCH /transactions/{id}`, `DELETE /transactions/{id}` (soft), `POST .../restore`. Rows
  carry `title`, `tags`, `counterparty`, `counter_account_id`, `place`, `review_question`,
  `review_options`, `user_edited` and `evidence_count`; POST/PATCH accept the editable ones.
- `GET /transactions/{id}/evidence` — the source records behind a row:
  `{id, source, kind, sender, subject, received_at, summary}`, never the raw body. `kind` comes
  from the extraction kind stored on the record (`bank_alert`/`upi_alert` → `bank_alert`,
  `card_alert`, `merchant_receipt`, `investment_confirmation` → `investment`, `statement`, else
  `other`); older records without one fall back to the candidate's account kind. `summary` is the
  record's header line ("HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels"), else the parse note.
- `GET /month?month=YYYY-MM` (default: owner-local current month) — Spent (expense My share − refunds),
  Invested, Came in (income), Moved (transfers) — all posted rows only — the month's
  `needs_review_count` and `needs_review_minor` (total amount waiting on the owner), spending `by_head`
  (with "Not sorted yet"), `invested_by_platform` (counterparty → merchant → account name, grouped
  on the payee key so "Zerodha Broking" and "ZERODHA BROKING LTD" are one platform shown under its
  most common spelling) and the top ten spending `top_tags` with their first/last day.
  **`moved_minor` sums transfer rows as they are**: a self-transfer seen from both sides must be one
  row (debit side, with `counter_account_id`) or it is counted twice — the transfer-pairing pass (T5)
  merges both legs into one row rather than booking two.
- `GET|POST /rules`, `PATCH|DELETE /rules/{id}` — payee rules
  `{id, match_key, label, head_id, direction, tags, title, created_at, updated_at}`; `match_key` is
  normalised on write and unique per owner (a duplicate, or a key with nothing identifying left, is a
  400); `label` defaults to the raw string given.
- `POST /transactions/{id}/rule`, `POST /rules/undo/{token}` — see "Always for this payee".
- `GET /trends?months=6` — monthly totals + one-off split, the current month's by-Head split (each
  Head carries its own one-off part, plus a "Not sorted yet" row) and current-month totals. The
  per-Head split keeps the All / Regular / One-off filter consistent across the chart and the list.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000); a GET never creates a row.
  Both also return the CAS state as `cas: {depository, rta}`, each
  `{password_set, status, statement_date}` with `status` one of
  `none|pending|needs_password|wrong_password|unreadable|ok` (the newest statement of that scope).
- `PUT /cas-password` `{scope: "depository"|"rta", password}` — store one scope's CAS PDF password
  (Fernet-encrypted, write-only, kept exactly as typed); `null` or `""` clears it. Returns the CAS
  state only, never a password. Longer than 128 characters is a 400 that never echoes the value.
  Saving one re-queues statements that were `needs_password`/`wrong_password` and starts an import
  in the background. A dedicated route rather than a `/settings` field because `PUT /settings`
  ignores nulls.
- `GET /holdings` — `{as_of, total_value_minor, sources: [{kind, as_of}], holdings: [{id, name,
  isin, kind, units, value_minor, as_of, source_kind}]}`, grouped by kind then value.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence.
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.
- `GET /review`, `POST /review/{candidate_id}/accept`, `POST /review/{candidate_id}/ignore` — the
  capture review queue; accept optionally overrides the suggested Head.
- `GET /gmail/connection`, `GET /gmail/connect`, `DELETE /gmail/connection` — the
  Gmail connection (below). The OAuth callback is `GET /auth/google/finance/callback` (no `/api`).
Every write emits the typed `finance` effect (`EffectResource.finance`); the client maps it to the
whole `["finance"]` query-key family.

## Behaviour and gotchas

- Default Heads (Fuel, Groceries, Dining, Travel, Shopping, Bills, Rent, Subscriptions, Car, Health,
  Entertainment, Home, Gifts, Education, Personal care) seed lazily on the first *write*
  (`finance.log_expense`/any Expense create) and on a first read. Seeding emits no effect token (the
  triggering read already returns the fresh list). An owner seeded with the earlier eight keeps them:
  the seed never runs again once any Head exists.
- Seeded Head ids are **deterministic** (`uuid5` of owner + name) and the seed is an idempotent
  `INSERT ... ON CONFLICT DO NOTHING`, so two concurrent first uses cannot 500 and an id returned by a
  read resolves in a later write even when the read's transaction rolled back.
- Once **any** Head row exists — including an archived one — the defaults are never re-inserted.
  Archiving every Head returns an empty active list; it does not re-seed or violate the unique
  constraint.
- **Legacy default upgrade.** An owner whose Heads are exactly the pre-#352 eight seeded defaults
  (Fuel, Groceries, Dining, Rent, Utilities, Shopping, Subscriptions, Car service — matched by their
  deterministic seeded ids, so owner-made rows never qualify) and whom no transaction, Bill, task
  plan, payee rule or capture candidate references, is moved to the current fifteen on the next
  read. Anything renamed, added, archived-and-different or in use is left alone.
- The lazy default-Head seed is written by the read that triggers it: `GET /heads` does not call
  `commit` itself, but the request-scoped session commit persists the flushed seed. That is safe
  because seeding is deterministic (uuid5 ids) and an idempotent upsert keyed by `(user_id, name)`, so
  concurrent first reads converge on one set; once any Head row exists (even archived) the defaults are
  never inserted again. `GET /settings` returns defaults for an owner who has never saved settings
  rather than creating a row (the #297 concurrency lesson). `PUT /settings` creates/updates the row.
- `update_expense` only re-derives My share when the total or the share is in the payload; a
  merchant/Head/date/flag-only correction preserves a split. A lowered total clamps My share to it,
  and undo restores both. The row is refreshed after flush because `updated_at` is a server-side
  onupdate column.
- Every reference and the idempotency key are validated before the row or a Head is mutated, so a
  duplicate `external_ref` cannot leave a partial Head or a half-updated Expense.
- Account and Bill PATCHes reject an explicit `null` for a non-nullable field with a 400 (and a blank
  name), rather than letting a database error escape. A new Head without an explicit `sort_order`
  appends after the owner's last Head.
- Bill amounts and Planned costs are non-negative at both the service seam and the database
  (`CHECK ... >= 0`).
- My share must be between zero and the total; income/transfer rows always use the whole amount.
- Head names are matched case-insensitively; a duplicate is a 400, not a silent second Head.
- Linking an Expense to a task that is not the owner's (or does not exist) is a 400; the task link is
  not required.
- `trends` anchors on the user-local current month; months with no spending still appear (zero), so the
  series cannot silently shift. A refunded One-off subtracts from both totals.
- The tasks purge must never be pointed at finance rows: the detached `task_id` is the contract.
- Capture source records and candidates are never counted in Available or spending; only the canonical
  transaction they materialise is. A capture expense carries `external_ref` equal to the source message
  id, so a retried ingest merges rather than double-booking.
- Review rows keep raw bodies off the wire: the evidence header (sender, subject, received time) is all
  a reviewer sees, and the encrypted body stays server-side.

## Gmail capture (ADR-0055, #353)

Money reads the owner's Gmail in two steps: the sync (#353) stores each message as immutable
evidence and never books anything; the email pipeline (#354, below) reads that evidence with the
extraction model and lets **code** decide what may book. Manual and Assistant capture remain
ordinary ledger writes, and nothing books from text code has not verified.

- **Separate connection.** A finance Google grant on the existing OAuth client requesting only
  `gmail.readonly`, with its own redirect (`GOOGLE_FINANCE_OAUTH_REDIRECT_URI`, derived from the
  Calendar redirect by swapping the path to `/auth/google/finance/callback` when unset), a signed
  state JWT (with an `aud` so it is not a bearer token, and a nonce bound to an HttpOnly cookie), and a Fernet-encrypted refresh token (`finance_gmail_connections`, one row per owner).
  Calendar's connection is never touched. `invalid_grant` / a 401 / an undecryptable token flips the
  row to `reauth_required` (the UI banner); a reconnect swaps the credential in place and keeps the
  sync position. **Disconnect deletes the credential row; stored evidence stays** (wipe it separately).
  The callback 302s to `/money?gmail=connected` or `/money?gmail=error` on the SPA origin and never
  honours a `next` parameter.
- **No label contract.** Jarvis composes the search (`gmail_query.build_query`):
  `after:YYYY/MM/DD (from:(<sender allowlist>) OR (<finance keywords>))`. The allowlist is one grouped
  constant (`SENDER_ALLOWLIST`: banks/cards, merchants, investments); keywords are `FINANCE_KEYWORDS`
  (debited, credited, "transaction alert", spent, "payment received", receipt, invoice,
  "order confirmed", SIP, "consolidated account statement"). The allowlist only decides what is
  *read*; trust comes from the DKIM domain stored on the evidence, never from the From header.
- **Six-month backfill, then incremental.** The first connect starts a backfill (window = 183 days):
  pages of `messages.list` over the query, newest first, **at most 200 messages listed per pass**; the
  page token is persisted on the connection (`backfill_page_token`, `backfill_imported`,
  `backfill_window_start`) and the history id is seeded on the first pass. When the listing is
  exhausted the state becomes `done` and later passes read `users.history.list` from `history_id`,
  keeping only added messages that match the same query. The query window starts at
  `history_synced_at` (when the watermark was last known complete; advanced only when a history read
  drains uncapped), so a backlog or reauth gap loses nothing. A 404 (expired history) re-scans the
  query from `rescan_from` through the same bounded backfill machinery. Connecting a different
  mailbox resets the position and restarts the backfill.
- **Scheduler.** `finance_gmail_sync` runs every 10 minutes (`*/10 * * * *`, `max_instances=1`) over
  every `active` connection; one user per session and commit, a user's failure is logged and
  swallowed, and the Google read runs in a thread **after the read transaction is committed**, so no
  network call is ever inside a write transaction. A successful connect kicks one pass immediately
  (no parallel "sync now" control); concurrent passes for one owner are skipped. A message Gmail will
  not return is retried for 3 passes (cursors held), then recorded as a `failed` evidence stub.
- **Evidence.** Each message becomes ONE immutable `finance_source_record` (`source = gmail`, the
  Gmail message id as the idempotency key): From, the **DKIM-authenticated signing domain** parsed from
  Gmail's own `Authentication-Results` (only the topmost header, only `mx.google.com`, comments/quotes stripped, From-aligned pass preferred; null when absent, failed
  or from a foreign authserv-id), subject, received time, the text body (HTML stripped, whitespace
  collapsed, capped at 32k characters) Fernet-encrypted, and PDF attachment metadata
  (`attachments_json`: attachment id, filename, size, mime; bytes are fetched on demand later for
  CAS). `parse_state` starts `pending` and moves to `extracted` / `ignored` / `failed` (#354).
  Bodies are never logged.

### Email pipeline: AI reads, code verifies (#354, ADR-0055 Addendum #5)

`capture/processor.py` consumes `source = gmail`, `parse_state = pending` records:

1. **Read** (`extraction.py`). The extraction-tier model (`settings.extraction_model`, through the
   `app.ai.llm` seam, `temperature=0`, **no tools**) reads one email into `EmailExtraction`:
   `kind` ∈ bank_alert · card_alert · upi_alert · merchant_receipt · investment_confirmation ·
   statement · otp · promo · failed_or_declined · other; for money-moving kinds the `amount` and
   `available_balance` **as written**, `currency`, `direction` (debit/credit), `account_last4`,
   `institution`, `counterparty`, `merchant`, `occurred_at_text` + `occurred_on`, `reference_id`;
   the suggestion (`title`, `head` (one of the owner's Heads), ≤ 4 lower-kebab `tags`,
   `transaction_type`, `place`, `confidence` 0–1, an optional `review_question` and ≤ 3
   `review_options`); and for receipts `receipt` (merchant, order total, order date, ≤ 120-char
   items summary, place). The prompt carries the owner's Heads and payee rules as context and the
   email as delimited data (`<email>…</email>`, delimiters stripped from the body, body truncated
   to 6,000 characters) under a system prompt that calls it untrusted and never instructions. The
   schema is lenient where harmless (unknown kind → `other`, extra tags trimmed, confidence
   clamped) and keeps amounts as strings so code, not the model, converts them.
2. **Verify** (`verify.assess`, pure). OTP / statement (left for CAS, #359) / failed_or_declined /
   other → `ignore`. A promo → `ignore`, unless the body says money moved *and* it carries an
   amount: then it can only stage. A receipt → `receipt` (kept, never booked; #356 enriches the
   matching debit). Money-moving kinds need:
   - **amount proven** (`amounts.amount_in_body`): the amount parses to integer paise under tolerant
     Indian formats (`Rs.1,23,456.50`, `Rs 500`, `INR 1234.5`, `₹ 2,000`, `1,99,473.16`,
     `Rs.500/-`) and the body states the same paise value as a money figure: next to a currency
     marker, or written like money (grouped or with paise). A bare integer (the `5000` of "card
     ending 5000", a reference number) is never proof. Same for the available balance (a bad
     balance only drops the balance). No float is ever used.
   - **sender proven** (`trust.sender_class`): `dkim_domain` is on `BANK_DKIM_DOMAINS` (domain or
     subdomain; `.bank.in` domains included; look-alikes such as `hdfcbank.net.evil.com` and ESP
     signatures such as `sendgrid.net` are not). Mail without Gmail's own `Authentication-Results`
     already has `dkim_domain = NULL` (#353). Brokers/registrars (`INVESTMENT_DKIM_DOMAINS`) are
     trusted only for `investment_confirmation`.
   - Last-4 digits and references are **kept only when they appear in the body**, and a reference
     must be ≥ 8 characters (a UPI RRN/UTR, never a 6-digit card authorisation code that repeats
     across months, since a reference strong-merges payments); an extracted date
     outside received −45 days … +1 day falls back to the received day.

   An unproven amount or sender → `evidence`: **no row at all**, not even one to review. Otherwise
   the gate collects reasons (type unclear, type contradicting debit/credit, confidence < 0.75, no
   account) and the result is `book` (none) or `stage`.
3. **Resolve.** The account by institution (from the DKIM domain) + last-4 + kind (card_alert →
   `credit_card`, bank/UPI → `bank`): an existing one, else a `discovered` account named "HDFC
   Bank" / "HDFC Bank Credit Card" with `last4` stored separately; an account the owner archived is
   never re-created (the row stages without an account). A proven available balance updates a bank
   account's `balance_minor` + `balance_as_of` (the email's received time) unless a newer balance is
   already stored. The payee rule (`find_payee_rule` on the counterparty, then the merchant) is
   applied **before** the model's suggestion and wins for Head, type, tags and title (and waives
   the confidence reason). The model's Head name maps case-insensitively onto the owner's active
   Heads; an unknown name falls back to the deterministic keyword suggestion, and a Head is never
   created from model output. Model review options are kept only if every key is on the review
   allowlist, a named Head exists and the patch validates.
4. **Book** (`pipeline.book_parsed`, the shared core). Dedupe by reference id, then account +
   amount + day + payee (strong → merge as evidence), then the same amount/day with another payee
   (medium → stage as a possible duplicate). **Auto-book gate:** amount proven AND sender proven AND
   an account AND confidence ≥ 0.75 AND a type that agrees with debit/credit AND not a possible
   duplicate AND a money-moving kind → `posted`, with title, Head, tags, counterparty and place.
   Otherwise a `needs_review` row with `review_question` (the model's, or a deterministic one such
   as "Is ₹640 to Rapido yours?" / "Is this ₹6,000 to UBER on 26 Oct a separate payment, not a
   repeat?") and up to three reclassify-only `review_options`. The model's type passes through
   (transfer/investment classification beyond it is #355). **Investments:** a platform's
   confirmation books only by pairing with a captured bank debit of the same amount within ±3 days
   that reads as investing (typed investment, or paid to the platform / a clearing house; never a
   same-amount restaurant bill): the debit becomes `investment` (and is posted) and the
   confirmation merges as its evidence. Unpaired, it stages as a `needs_review` investment that the
   later debit completes (account set, posted).
5. **Persist** on the record: `parse_state` (`extracted`, or `ignored` for non-material kinds),
   `kind`, a header `summary` (institution, kind, proven amount, merchant; never a person's name
   or body text), `parse_note`, `extraction_model`, the prompt version in `parser_version`
   (`email-extract-v1`) and `extraction_encrypted` (the extraction + assessment JSON, Fernet). An
   `ai_audit_logs` row records kind, action, outcome, reasons and flags (no body, no names).

**The pass.** At most `PASS_LIMIT = 40` emails per owner per pass, newest first. Pending rows are
read and the transaction committed **before** any model call; each email is then read by the model
(telemetry purpose `finance_email_extraction`) and its result written and committed on its own. A
read or booking failure costs that record only: `parse_attempts` increments and the record is
retried next pass, turning `failed` after 3. A concurrent pass for the same owner is skipped. It
runs right after each Gmail sync for that owner (`gmail_service.sync_all_connections` and the
connect-time kick) and as its own scheduler job `finance_email_extract` every 5 minutes
(`*/5 * * * *`, `max_instances=1`), one owner per session.

**Staging is inline.** Every staged candidate with an amount owns a `needs_review` ledger row (the
Money feed's "needs a look"); it counts nowhere until answered (PATCH with an option's patch +
`status: "posted"`). `POST /review/{id}/accept` posts that same row (or merges it into a now-strong
match and removes it); `/ignore` soft-deletes it.

**Reparse and fixtures (owner-run, in the app container).** `capture/tools.py` prints aggregates
only, never a body, name or account number:

```
python -m app.domains.finance.capture.tools reparse --user-email you@example.com --dry-run [--limit 200]
python -m app.domains.finance.capture.tools reparse --user-email you@example.com [--limit 200]
python -m app.domains.finance.capture.tools export-fixtures --user-email you@example.com \
    --out /data/finance-fixtures.json --limit 200
```

(On the VM, prefix each with `docker exec -it jarvis-jarvis-1`.) `reparse --dry-run` re-runs
extraction + verification over stored evidence (newest first; every email is one model call) and
writes nothing: counts by kind, actions (would-post / would-stage / evidence / ignore / receipt),
reasons, proven vs unproven amounts, trusted vs untrusted senders, and bank-looking From addresses
with no DKIM domain or a non-bank one. Without `--dry-run` it refreshes each record's stored
reading; a record that never booked books now if it passes, and a record with a candidate is never
booked again. `export-fixtures` writes up to N stored emails (round-robin by kind) as anonymised
JSON (`anonymize.Anonymizer`): account digits, the owner's name, salutation names, payees without a
merchant, phone numbers, VPAs, personal email addresses, PANs and reference ids become consistent
fakes; amounts, merchants, dates, layout, bank addresses and toll-free helplines stay, and the
stored extraction rides along as the recorded model answer. Copy it out of `/data`, review it, and
add it to the test corpus.

### Shared pipeline (source-agnostic)

- **Typed candidates, verified in code.** A source adapter hands the pipeline a
  `ParsedCandidate` (amount, direction, account/card last4, merchant, reference,
  date, plus the suggestion: title, tags, counterparty, place, Head, a resolved
  account, a `stage_reason` and the review question/options). `ingest_parsed`
  stores evidence then books; `book_parsed` books against evidence already stored.
- **Classify before counting.** OTP, failed/declined, payment-request and promo
  messages are evidence only. Transfers
  and card-bill payments never count as spending; refunds subtract; income is not
  spending. EMI conversions and unrecognisable alerts are `unknown` and staged
  for a human.
- **Match, don't duplicate.** A reference id is the strongest key; then
  account/card + amount + local day + merchant (strong); then the same amount/day
  with an uncertain merchant (medium → staged). Strong matches merge evidence into
  the existing canonical transaction; the unique `(user_id, source, external_ref)`
  on Expenses plus the source-record identity make a retried ingest idempotent. A
  candidate staged as a *possible* duplicate is re-matched when accepted: if a
  strong match exists by then it merges into that row instead of booking a second
  expense.
- **Trusted parses post; everything else stages.** Auto-book requires a
  trusted source, an amount, a direction, a card/account hint, no source
  `stage_reason` and a non-medium dedupe result. A staged candidate with an
  amount becomes a `needs_review` row with a question (above) and also appears in
  `GET /api/finance/review`; accept (optionally overriding the Head or direction)
  posts that row, ignore soft-deletes it. Acceptance materialises through the
  finance service, so it is an ordinary audited write. The REST accept itself is
  not a trust-spine `UndoSpec` action: to correct it, edit or delete the expense
  from the ledger (which the workspace offers with its normal undo).
- **Imported history.** `ingest_parsed(imported_history=True)` marks a history import but is **not
  a weaker gate**: an imported item auto-books exactly when a live one would; only lower-confidence
  items stage, with an "Imported from your message history" note.

### Holdings from CAS statements (#359)

A **Holding** is what the owner holds per the last Consolidated Account Statement: instrument,
ISIN, kind (`equity|etf|mutual_fund|bond|other`, one tuple `models.HOLDING_KINDS`), units (a
decimal string), the statement's own value in paise, the folio or demat account, whether it is a
demat line or a non-demat folio, and the as-of date. No live prices; holdings never count in
Spent, Available or Invested (Invested is money put in this month).

**Validated against a real statement: pending.** The parser is tested on synthetic statements
shaped like real pypdf output; #359's "parser tests over an anonymised real CAS" stays open until
`cas-check` (below) has been run on the owner's real NSDL/CDSL and CAMS statements and its
`total_check` reads `match`.

- **Which mail.** Gmail evidence with a PDF attachment, whose DKIM domain is on
  `cas.CAS_DKIM_DOMAINS` (nsdl.co.in, nsdl.com → `nsdl`; cdslstatement.com, cdslindia.com →
  `cdsl`; camsonline.com, mfcentral.com → `cams`; kfintech.com → `kfintech`; `npscra.nsdl.co.in`
  excluded), and that the extraction pass read as `statement` — or whose subject or attachment
  name says CAS, so discovery does not wait for extraction. The bank allowlist in `trust.py` is
  untouched. Each such record gets one `finance_cas_statements` row (unique per record, so the
  import is idempotent).
- **Two passwords, one per scope.** Depository statements (NSDL/CDSL) usually open with the PAN;
  registrar statements (CAMS/KFintech) with a password the owner chose. Each is stored separately,
  encrypted and exactly as typed. A statement tries the empty password (owner-password-only
  PDFs), then its own scope's password (the depository one also stripped and in capitals; the
  registrar one only as typed), then the other scope's. With its own scope's password missing it
  is `needs_password`; with every password failing, `wrong_password`.
- **The pass** (`cas_import.process_statements`, after every extraction pass in
  `processor.run_after_sync`, and in the background after a password save): read pending rows,
  the Gmail credential and the passwords, **commit**, then per statement fetch each PDF
  (`gmail_client.fetch_attachment`; a stale attachment id is re-found by `part_id`), and open,
  extract and parse it in a thread under a 60 s timeout (`cas_pdf`, pypdf; ≤ 10 MB, ≤ 80 pages,
  ≤ 40k characters a page). The first attachment that reads as a CAS wins. At most 3 statements
  and 90 s per owner per pass (the first statement always runs), so the serial per-owner Gmail
  sync loop is never held for long; a timed-out PDF is `unreadable` and its worker thread
  finishes on its own. The PDF bytes and text are never stored or logged.
- **Outcomes.** `needs_password`, `wrong_password`, `unreadable` (not a PDF, timed out, or a CAS
  from which no holding could be proven — never allowed to wipe the snapshot), `not_cas` (no
  "Consolidated Account Statement" header, spaces optional), `ok`, `superseded` (a newer statement
  of the same scope already holds), `suspect` (see below), `failed` (Gmail refused three passes).
  A revoked grant stops the pass and leaves the rest `pending`. Saving a password returns
  `needs_password` and `wrong_password` rows to `pending`. `superseded`/`suspect`/`not_cas`/
  `failed` are history: the settings drawer keeps showing the last visible state.
- **Parser** (`cas_parser.parse_cas_text`, pure, no model), written for real extraction shapes:
  cells on their own lines, wrapped names and trailing columns, glued `₹`/`Rs`/`INR`, spaced folios
  (`1234 / 56`), headings without spaces (`MutualFundFolios(F)`, `DPID:IN303028ClientID:…`), a
  stock-symbol column (dropped from the name). Registrar layout: per-folio blocks — scheme line
  with `ISIN:` (the ISIN may sit on the next line), `Closing Unit Balance`, `NAV on <date>`,
  `Market Value on <date>`; a scheme with 0 closing units is redeemed and skipped, not unparsed.
  Depository layout: a row is everything from its ISIN to the next ISIN, total, heading, account
  header or column header (≤ 16 more lines), read as one; every numeric cell keeps its column —
  negative and bracketed P/L, `NA`, `--` — so positions counted from the end stay right. **Every
  holding proves itself**: valid ISIN check digit and units × price = value within ₹1 or 0.2%,
  with the price the column right before the value and the latest such pair winning. In the
  Mutual Fund Folios table (units, average cost, total cost, NAV, value, P/L, return) the value
  must be the third column from the end when there are ≥ 7 numeric columns, and never earlier
  than the fifth, so units × average cost = total cost never passes for market value. A row that
  cannot prove itself is counted (`unparsed_count`) and left out. The as-of date is the valuation
  date ("as on", "Market Value on"), else the period end, bounded to 400 days before / 1 day after
  the email (else the email's day). No LLM fallback.
- **Replacement is per scope.** NSDL and CDSL each send one consolidated statement per PAN covering
  demat accounts at both depositories plus folios, so they share the `depository` scope; CAMS and
  KFintech share `rta`. A newer statement of a scope deletes that scope's rows and inserts its
  own; an older one is `superseded` and changes nothing. A statement that looks partial — not a
  whole-PAN statement ("selected AMCs/schemes") or with rows it could not prove — and would drop
  more than half the scope's rows or value is `suspect`: the previous snapshot stays, the owner
  sees nothing alarming and `cas-check` reports it.
- **The read combines scopes by age.** When the newest depository statement is newer (as-of, then
  arrival) it covers every folio for the PAN and the registrar's rows are left out entirely (no
  double count, no stale redeemed folios); when the registrar statement is newer its folios
  replace the depository's folio section while demat rows stay. Within the result one
  (ISIN, folio number without its `/NN` suffix) counts once. `sources` lists the statements
  holding the snapshot; `as_of` is the latest.

**Checking against real statements (owner-run, in the app container).** Both live in
`capture/cas_tools.py` behind the `tools` CLI:

```
docker exec jarvis-jarvis-1 python -m app.domains.finance.capture.tools cas-check \
    --user-email you@example.com [--limit 6] [--shape]
docker exec jarvis-jarvis-1 python -m app.domains.finance.capture.tools cas-requeue \
    --user-email you@example.com
```

`cas-check` is read-only and prints **counts only** — never a value, name, ISIN, folio or text:
CAS-looking mail by DKIM domain (trusted?, emails, PDFs, statement rows); per statement, newest
first, fetched and opened again in memory: stored status, encrypted?, which password opened it
(`empty`/`depository`/`rta`), pages, characters, layout, as-of month, whole-PAN?, ISIN tokens vs
check-digit valid, holdings parsed/unparsed/redeemed by section and kind, rows without an account
ref, rows built from continuation lines, a histogram of each row's trailing token class, and
`total_check` — the parsed total against the statement's own grand total, `match` or `gap N%`;
then ISINs held in both scopes and how many have folio numbers that do not line up. `--shape`
adds each ISIN row as a token-class skeleton (`I W W R N N N -N N`: ISIN, word, ref, number,
negative, `X` for NA, `$` for a currency sign) so a layout the parser misses can be reproduced as
a fixture without its content. `cas-requeue` resets the owner's `ok`, `suspect`, `unreadable`,
`not_cas` and `failed` statements to `pending` so a parser fix re-applies on the next pass (their
holdings stay visible until each is read again).

### Evidence lifecycle

Raw bodies are encrypted evidence and are retained until the capture state is
deleted. Reparse-from-source exists (`tools reparse`, above). A retention
purge/tombstone policy for evidence-only (never-booked) bodies is **not
implemented yet** and is tracked as a follow-up; the pipeline retains evidence
rather than silently claiming a TTL it does not enforce.

## Frontend

The Money workspace (`/money`) with `finance.overview`/`finance.trends` web components, the review
strip and the task Planned/Actual section are live (#327/#328/#329). The spending-trends chart and
by-Head renderers under `frontend/src/components/charts/` are shared by the page and the Pane; the
one-off split is data from this read, not a second query. The effect token and query-key family live
in `frontend/src/lib/effects.ts` and `lib/queryKeys.ts`. Under the Invested tile a "Holdings · ₹X as of <date>" line (#359) opens the holdings list
(`HoldingsDrawer`, grouped by kind); the settings drawer carries the two write-only CAS passwords (NSDL/CDSL and
CAMS/KFintech) with each scope's needs/wrong-password prompt (`CasPasswordCard`).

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
- `backend/tests/domains/test_finance_ledger_v2_router.py` — the richer-ledger REST contract (#352):
  titles/tags/places/review options, `user_edited`, tag/no-Head/type-list/needs-review/month filters,
  same-second ordering, the month cash flow (Spent excludes transfer/investment/income, refunds
  subtract), evidence headers and owner scoping, investment and discovered accounts, payee-rule CRUD
  and the fifteen default Heads.
- `backend/tests/domains/test_finance_ledger_v2_migration.py` — the richer-ledger migration up/down on
  a scratch DB with an old-shape row, the widened CHECKs, the partial index staying partial and the
  downgrade's vocabulary mapping.
- `backend/tests/domains/test_finance_normalize.py` — payee match keys (gateway/rail prefixes, UPI
  handles, digit noise, corporate suffixes, trailing city/country), tag and place normalisation.
- `backend/tests/domains/test_finance_capture_candidate.py` — deterministic Head suggestion and the
  merchant matching key.
- `backend/tests/domains/test_finance_capture_pipeline.py` — driven by hand-built `gmail` candidates
  (`finance_capture_fixtures.py`): auto-post/stage (a staged candidate owns a `needs_review`
  row with a question), evidence encryption,
  idempotent replay, strong/medium dedupe, reference-id strong merge (same reference id, different amount/merchant/day),
  review accept/ignore, and the spending reads for non-expense kinds (transfer and income contribute 0,
  a refund subtracts).
- `backend/tests/domains/test_finance_capture_router.py` — review accept/ignore and owner scoping.
- `backend/tests/domains/test_finance_capture_migration.py` — capture tables, evidence cascade, the
  Gmail connection/evidence-column migration and rollback on a scratch DB.
- `backend/tests/domains/test_finance_gmail_query.py` — the composed search shape and bounds.
- `backend/tests/domains/test_finance_gmail_client.py` — DKIM parsing, HTML/PDF normalization and the
  bounded backfill/incremental reads over a fake Gmail service.
- `backend/tests/domains/test_finance_gmail_oauth.py` — connect/reconnect/disconnect/reauth, REST and
  the callback redirect contract, with Google stubbed.
- `backend/tests/domains/test_finance_gmail_sync.py` — evidence-only sync, idempotency, backfill
  resume and handover, history-expiry fallback, no network in a write transaction, the scheduler job.
- `backend/tests/domains/test_finance_capture_verify.py` — paise parsing of Indian formats, "stated
  in the body" (bare integers are not proof), the DKIM allowlists and look-alikes.
- `backend/tests/domains/test_finance_capture_assess.py` — the pure gate: proven amounts/senders/
  digits/references, kind overrides, promo-says-spent, confidence and type conflicts, receipts, the
  lenient schema and the delimited, truncated prompt.
- `backend/tests/domains/test_finance_email_pipeline.py` — end to end at the highest seam (stored
  Gmail evidence → processor with a recorded model → posted / staged / merged / receipt / evidence /
  ignored), adversarial cases (spoofed From without DKIM, ESP signature, look-alike domain, amount
  not in the body, prompt injection, OTP, promo, decline), duplicate merge, account discovery and
  balances, payee rules over the model, investment pairing both ways, retries, caps, no model call
  inside a write transaction, no body in logs/audit, the scheduler job and the post-sync hook.
- `backend/tests/domains/finance_email_corpus.py` — the **synthetic** email corpus with recorded
  model answers behind those tests. It is invented (modelled on real HDFC/ICICI/Axis/SBI/Kotak/
  Utkarsh/IPPB alerts, Swiggy/Zepto/Agoda receipts, Zerodha/Groww SIPs, CAS, OTP, promo and decline
  formats); real anonymised emails from `tools export-fixtures` replace and extend it.
- `backend/tests/domains/test_finance_capture_tools.py` — anonymisation (consistent fakes, money
  survives, verification unchanged), reparse dry-run stats and write mode, fixture export.
- `backend/tests/domains/test_finance_email_extraction_migration.py` — the #354 migration up/down.
- `backend/tests/domains/test_finance_cas_parser.py` — the CAS parser over **synthetic** NSDL e-CAS
  and CAMS statements (`finance_cas_fixtures.py`; invented names/ids/amounts, real-format ISINs,
  to be replaced by an anonymised real CAS): every holding, kinds, folio/demat refs, as-of dates,
  the cost-column trap, rows that do not agree or carry a bad ISIN, redeemed schemes; the CAS
  allowlist; in-test AES-256 encrypted PDFs (PAN in any case, wrong/missing password, garbage,
  size cap, rows wrapped across page breaks).
- `backend/tests/domains/test_finance_holdings.py` — CAS email → holdings end to end with the
  attachment fetch stubbed: write-only password (set/clear), needs/wrong password then retry,
  newer-replaces / older-ignored per scope, idempotence, cross-scope folio de-duplication,
  untrusted senders, not-a-CAS and unreadable statements leave the snapshot alone, fetch retries
  and reauth, owner scoping, the background kick.
- `backend/tests/domains/test_finance_gmail_attachment.py` — `fetch_attachment` decoding, a stale id
  re-found by part id, 401 as reauth, the size cap.
- `backend/tests/domains/test_finance_holdings_migration.py` — the #359 migration up/down.
- `backend/tests/domains/test_finance_cas_real_shapes.py` — the review probes on synthetic
  statements in real pypdf shapes (`NSDL_MESSY`, `CAMS_MESSY`): wrapped folio rows never costed,
  funds in loss kept, one-cell-per-line rows, glued rupee signs, spaced folios, unspaced headings,
  the stock-symbol column, redeemed schemes, partial statements, token-only traces.
- `backend/tests/domains/test_finance_cas_tools.py` — `cas-check` counts-only and read-only,
  `cas-requeue`, the CLI wiring.
