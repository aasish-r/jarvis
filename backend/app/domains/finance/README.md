# Finance domain

Money is the owner's personal ledger and the one trustworthy answer to "how much can I spend before
payday?". This README is the living record of what the domain does; update it when behaviour changes.
The architecture and capture decisions are [ADR-0054](../../../../docs/adr/0054-finance-is-a-jarvis-domain.md)
and [ADR-0055](../../../../docs/adr/0055-money-capture-is-evidence-first-and-human-reviewed.md).

## Files

- `models.py` — `FinanceAccount` (bank money on hand, a credit card, an investment platform or a
  `wallet`: a FASTag keyed by the vehicle's last four digits (#354), or the Amazon Pay balance (#544)),
  `FinanceHead` (an owner-defined spending Head), `FinanceTransaction` (the Expense primitive and the
  only ledger row), `FinanceTaskBudget` (the optional Planned cost of a task), `FinanceBill` (a known
  upcoming charge), `FinanceValueLink` (a manual saved / earned link, #520), `FinanceSettings` (payday day + buffer + the salary, #558),
  `FinancePayeeRule` (what the owner taught Jarvis about one payee) and `FinanceHolding` (what the
  owner holds per the last CAS statement, #359). Constants for the allowed vocabularies, the spending directions, the
  tag limits and the fifteen default Heads live here too.
- `wallets.py` — the wallet read side (#544): derived balance, month spend, `wallet_label` / `wallets_summary` for the Assistant (see "Wallets").
- `capture/balance_notice.py` — reads a bank's daily balance notice and sets the confirmed bank account's balance (no model call; see "Bank balance notices").
- `capture/amazon_pay.py` — pairs an Amazon Pay wallet payment with the bank or card charge of the same payment (`find_pair` / `fold`, #544).
- `places.py` — the curated city gazetteer, FASTag plaza table and the evidence check (#361).
- `trips.py` — home-city inference and derived trip tags (#361).
- `normalize.py` — pure text normalisers: `payee_match_key` (the **one** payee-rule key; the email
  pipeline and "always for this payee" reuse it), `normalize_tags` and `normalize_place`.
- `windows.py` — pure date arithmetic: the payday window (strictly after the user-local today, clamped
  to month length), month spans and a Bill's one occurrence inside the window. No DB and no clock, so
  every boundary is unit-tested on its own.
- `recurring.py` — the one recurring detector (#524): pure `detect` over payee-history `Charge`s (no DB,
  no clock); `service.recurring_payees` loads the rows and calls it.
- `money.py` — the one rupee ⇄ paise conversion (integer minor units) and Indian-grouped formatting for
  Assistant prose.
- `review_queue.py` — the open **Money questions**, derived from the ledger (no stored state): one
  per Discovered account its waiting rows ask about, one per other `needs_review` row, in review
  order. Every consumer (the bell, the Conversation's Money review, "what's next") reads this.
- `renewal.py` — renewal prompts (#521): the pure gate, the daily raise (bell item + push) and the
  four answers (see "Renewal prompts").
- `review_bell.py` — mirrors those questions into a few `finance_review` bell suggestions after
  every ledger write (see "Money questions in the bell and the Conversation").
- `statement_bell.py` — mirrors what locked card statements, loan reports and CAS statements wait on
  (`waiting_on`) into `statement_unlock` bell items (see "Statement unlock").
- `card_names.py` — card names (#563): the subject reader, the naming pass after each email pass and
  the `card_name` bell items (see "Card names").
- `unlock_answers.py` — the two bell answers, `POST /unlock/fact` and `POST /unlock/password`, and the
  tried-format reveal `POST /unlock/reveal` (#547).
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
  The email pipeline (#354) adds `triage.py` (the deterministic pre-triage that settles mail with
  no model call), `extraction.py` (the model's strict schema, body shrinking and the nonce-delimited
  prompt), `amounts.py` (paise from strictly grouped amounts; money figures and verb anchoring),
  `trust.py` (the DKIM bank / platform / merchant allowlists), `verify.py` (the pure gate:
  `assess`), `accounts.py` (discovery by institution + last-4, confirmation when the alert proves it, balances), `investments.py`
  (confirmation ↔ bank-debit pairing and the one `INVESTMENT_PLATFORMS` allowlist), `own_money.py` (self-transfers, card bills, platforms; leg pairing; the one-time backfill, #355; the one-time money-hygiene questions), `hygiene.py` (pure own-money / toll / card-bill wording), `cashback.py` (pure: does the alert prove a card credit is cashback, a reward redemption or a fee reversal; #527; its one-time backfill is in `own_money.py`), `fastag.py` (FASTag tolls read by code: vehicle → wallet, plaza, dedupe key), `requeue.py` (the one-time re-read of rows booked before the real-data fixes), `debit_card_repair.py` (the one-time #566 repair of debit-card alerts booked on a fake credit card), `processor.py` (the bounded pass: claim → triage → read →
  verify → resolve → book → persist), `anonymize.py` and `tools.py` (the owner's reparse /
  export-fixtures CLI). Holdings (#359) add `cas.py` (the CAS DKIM allowlist and scopes),
  `cas_pdf.py` (in-memory PDF decrypt + text), `cas_parser.py` (deterministic CAS text →
  holdings), `cas_import.py` (the bounded import pass, queued from `processor.handle_statement`)
  and `cas_tools.py` (`cas-check`, `cas-requeue`). Card statements (#528) add `card_reader.py`
  (one model read of any trusted bank's statement, grounded by code, #543) and `card_statements.py`
  (the bounded pass, the facts read with alert dedupe and the fee Bill suggestion). Locked
  statements (#543) add `unlock.py` (the resolver every pass shares), `recipes.py` (the seed password
  formats as token recipes), `unlock_contract.py` (the `waiting_on` and answer shapes) and
  `statement_patterns.py` (legacy: only the institution-to-issuer helpers are still used).
- Capabilities live beside the other Assistant surfaces in `backend/app/ai/capabilities/finance.py`;
  View Component specs for `finance.overview` and `finance.trends` are in
  `backend/app/ai/capabilities/views.py`.

## The ledger contract

- **An Expense stores the total paid and My share.** `amount_minor` is the whole bill;
  `my_share_minor` is the owner's part and defaults to it. Spending, trends and Actual cost aggregate
  **My share only** — paying ₹6,000 for a ₹2,000 dinner counts ₹2,000. There is no receivable, person,
  group or settlement record: the amount coming back is a plain note.
- **A row has one type** (`direction`): `expense`, `refund`, `income`, `transfer` (Moved between
  yours), `investment` or `family`. **Only expenses and refunds are spending** — refunds subtract;
  income, transfers, investments and family never count in spending, trends, month spend or a task's
  Actual cost, and are never split (My share is the whole amount). Each has its own month figure
  instead.
- **Family money** (`family`) is money sent to or received from family: never Spent and never Came
  in. It is the one type that does not say which way the money went, so a family row also stores
  `flow` (`out` sent, `in` received; NULL on every other type, and cleared when a row leaves
  family). **Becoming family keeps the side of the type the row had**: income and refunds came in,
  expenses and investments went out, and a transfer takes its side from its email evidence (a
  credit leg came in; no evidence → sent). An explicit `flow` (POST/PATCH, or the Assistant's log)
  wins; a new family row defaults to sent. A changed `flow` claims the row like a changed type. The DB CHECK `ck_finance_transactions_flow` keeps them together: a family row always has a flow and no other row has one.
- **An unanswered row never counts in Spent.** A `needs_review` row's type is still a guess, so it
  is left out of Spent, Invested, Came in, Moved, the trends totals and the overview's month total
  until the owner answers; the month reports it as `needs_review_count` / `needs_review_minor`
  ("waiting on you"). The list's `total_minor` leaves them out too unless the filter asks for them
  (`needs_review=true` / `status=needs_review`), so the list, the month and `finance.summary` agree;
  `total_count` still counts every matching row. A task's Actual cost still counts linked rows.
- **Probably spending** (#526) is the one place a waiting row is counted: a separately labelled
  estimate beside Spent, never added to it. `service.probably_spending(db, user_id, date_from=,
  date_to=, **filters)` returns `{"YYYY-MM": ProbablySpending(minor, count)}`: the feed's filters
  apply, then only `needs_review` expenses (My share summed) whose staged candidate
  (`status == "staged"`, `transaction_id` = the row) has a non-empty `review_reasons` and none of
  these (every reason of every staged candidate is checked): type / own-money (`low_confidence`,
  `type_unclear`, `type_conflict`, `investment_unpaired`, `self_transfer_unpaired`, `card_unknown`),
  `possible_duplicate`, amount not proven (`no_amount`, `amount_unverified`, `amount_unanchored`,
  `amount_ambiguous`) and `failure_language`. A row with no candidate or no reasons is excluded (nothing
  is proven about it), as is one whose counterparty/merchant/title reads as money moved
  (`hygiene.says_moved`), whose payee reads as a card bill (`hygiene.reads_card_bill`) or whose tags say
  own money (`hygiene.has_own_money_tag`: `loan`, `transfer`; never `credit-card`, which the model puts
  on ordinary card purchases, so those are spending and are not re-asked by the hygiene pass). Own
  money fixes: a one-word owner name gets its surname from their account e-mail address, else from a
  transfer payee they confirmed (`own_money._owner_name`); `neokred` is a rail word; creating or
  confirming an own account re-reads waiting rows naming its last-4 (`own_money.reclassify_for_account`);
  a card-bill payee the owner already answered is not asked again. The predicate is
  `probably_spending.qualifies`. It is exposed as `probably_spending_minor` / `_count` on the month,
  the overview's month and each trends month (plus `current_month_probably_spending_*`, following the
  trends filters), as `finance.summary`'s `probably_spending_label`, and as `UsualPrice.skipped_waiting`.
- **One-off** is a flag, not a category: trends can separate irregular spends from the regular baseline.
  Capture proposes it for an Expense it creates (see the email pipeline); the owner can flip it, and
  no later pass overwrites it.
- **Recurring / Everyday / One-off** (#517) split every trends month. One-off is the row's flag and
  wins. Otherwise a row is **Recurring** when its payee (`payee_key_of`) was a monthly or yearly payee
  per the detector (#524) as of that month's end, capped at today; "likely yearly" is not Recurring.
  Everything else is **Everyday**, so recurring + everyday + one-off always equals the total. The
  detector reads the whole ledger, not the chart's filter, so "dining only" still marks a subscription
  recurring; a subscription that has since stopped stays Recurring in the months it ran. The chart
  stacks the three with the month's Probably spending (#526) as a pale "probably" ghost on top, never
  in the total. `finance.summary` takes `months`, `head`, `tag` and `direction` (the Money page's chart
  filters) and applies them to the `finance.trends` View only; the View params also carry a
  `filter_label` (e.g. "Dining · last 12 months").
- **Cashback** (#527) is a flag on a `refund`, not a type: a credit on a credit card whose own
  wording proves cashback, a reward-points redemption or a fee reversal. The row stays on the card
  account that was credited and still lowers total Spent (`month_spend`, the month's Spent, Available
  and the trends totals), but it belongs to **no Head**: `spending_by_head`, the month's `by_head`,
  `head_monthly_spend` (the One-off baseline) and any feed filter by a Head (including
  `head_id=none`, "Not sorted yet": the list, its total and the trend) leave it out, by the flag
  whatever `head_id` the row carries (`service._head_attributed`). Capture sets it (below); the owner
  can set it on a new refund or flip it on one (`cashback` on create / PATCH); setting it on any
  other type is a 400, and retyping a row away from refund
  clears it. It is not part of `user_edited`'s claims (like One-off). Card value per card account
  (#520) counts these rows.
- **Titles, tags, places.** `title` is the human line the feed shows (the UI falls back to `merchant`).
  `tags` is a JSON list normalised to lower-kebab, de-duplicated, at most 8 tags of at most 40 chars;
  normalisation is Unicode-aware (letters, digits and combining marks in any script survive, so
  `café-run` and Telugu/Hindi tags keep their script) and trims rather than rejects, the same way for
  the owner, the Assistant and capture. A trip is just a tag (`vizag-trip`), not a separate record.
  `place` is a normalised city/locality, set by capture or REST (the Assistant's write tools do not
  take it, ADR-0042 addendum #11).
- **`counterparty`** is the payee/payer (for an investment, the platform). **`counter_account_id`** is
  the other own account of a transfer, or the `investment` account an investment went to (or a
  redemption came from); it must be the owner's and differ from `account_id`. Every read that
  treats it as money moved into that account also checks the row is a `transfer`.
- **Inline review.** A `needs_review` row may carry `review_question` and up to three
  `review_options` (`{label, patch}`). A one-tap answer may only reclassify the row: a patch may carry
  `direction`, `head_id`, `head`, `title`, `tags`, `counterparty`, `counter_account_id`, `place` and
  `one_off` — never money, the date, the account, the source identity, a task link, a note, the
  merchant or review state. `direction` may be `family` (the row keeps its side, so one answer
  works on a debit or a credit); `service.person_payee_review_options(side, current)` is the
  "spending, family or money moved?" answer set for a payment to or from a person (debit:
  Spending / Family / Moved to my account; credit: Came in / Family / Moved from my account; the
  booked type first; with no proven side: Family — sent / Family — received / Spending, the first two setting `flow`). A patch may carry `flow` only beside `direction: family`. Question text stays with capture. It is validated as a `TransactionUpdate`, every reference must already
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
  Money sent to an `investment` account is **Invested**, never Moved, even when it is a bank
  account the owner sends money to only to invest (tracker #3: HDFC ••4522): a debit naming it is
  an `investment` out of the sending account, counterparty "<name> ••<last4>", with
  `counter_account_id` on it; a credit from it is a redemption (see Own money below).
  Migration `2026_12_04_finance_investment_account_4522` repaired production: the live HDFC
  ••4522 bank account that never had a balance and has nothing booked on it became
  `investment`, and the posted, captured, un-edited debits that went to it (a transfer pointing
  at it, or a row whose title/payee names `A/c x4522`) were retyped `investment` as above. It is
  not archived: archiving would take those rows out of every total.
  `discovered` marks an account Jarvis created from evidence and has not confirmed; any owner PATCH
  other than archiving (or `{discovered: false}`) confirms it — archiving a discovered account is
  not a confirmation. **Archiving is "not mine / not used"**: an owner PATCH `is_archived: true`
  takes the account's waiting rows and every captured row the owner never edited out of the ledger
  (soft-deleted, stamped with `archived_at`), so they leave every total; manual and owner-edited
  rows stay. `is_archived: false` (Restore, or the archive toast's Undo) brings back exactly the
  rows stamped with that moment.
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
  inflow/outflow boundary (refund/income vs expense/investment/transfer, a family row by its
  `flow`; head and tags still apply). **Family is both sides by nature**: a `family` rule retypes
  the payee's expenses, income and transfers either way (each keeping its side), but never a
  refund (a merchant's money back) or an investment (`service.rule_retypes`). A non-family rule
  retypes a family row only on the same side, and clears its `flow`. Undo restores `flow` only together with the
  type. My share follows a type that is not expense/refund. Status stays as it is, with one
  exception: when the source row is **posted** (the owner just answered it), the payee's other
  waiting rows in the same *payee group* (`review_queue.payee_group_key`: a type question on the
  same side of the money flow; never an account question, a question about one payment, or a row
  the owner edited) are answered too: filled by the rule and posted with a status-only update that
  never sets `user_edited`. So marking one payment "rent" or "friend" clears that payee's other
  waiting questions and their bell items. Undo puts those rows back to `needs_review` (only while
  they still hold `posted`) along with the fields. Returns
  `{rule, applied_count, undo_token}`. The token is a `finance_rule_undos` row holding, per changed
  row and for the rule, the before and applied values; `POST /rules/undo/{token}` (204) reverts each
  field only while it still holds the applied value (so later edits or a newer application stay),
  deletes a rule the action created only if it is unchanged, skips rows the owner has edited since,
  never resurrects a deleted rule, expires after 24 hours, and is a 404 when unknown, used, expired
  or another owner's. Both writes emit the finance effect.
  A Money answer with `for_payee` (#522) calls this same service, which posts the payee's other
  waiting group rows itself. The drawer's "Always for {payee}" starts on when the row is waiting
  and its question is a payee question (`TransactionResponse.payee_question`), off otherwise.

## Available

One read returns the number **and** the rows that explain it:

```
window            = start (user-local today) → next payday strictly after today
money_on_hand     = Σ bank balances (never a wallet / FASTag or an investment platform)
card_dues         = Σ card bills due in the window that are not paid (see "Card bills");
                    never a card balance
bills_due         = Σ one occurrence of each declared Bill inside the window (overdue included;
                    a monthly or yearly Bill rolls to its next occurrence), except a Bill whose
                    current cycle already has an attached payment
planned_task_costs= Σ Planned cost of open tasks whose scheduled/due date is at or before window end
buffer            = owner setting (default ₹10,000)
available         = money_on_hand − card_dues − bills_due − planned_task_costs − buffer
```

`bills` lists the declared Bills and the card bills of the window in one list (due date, then name);
a card bill a payment covered stays listed as `paid` but is never added. So a card bill paid from the
bank lowers Available exactly once, through the bank balance's own drop (AC9).

**After salary (#558).** `after_salary` is Available's second answer, over the window after this one
(payday → the following payday, `windows.next_payday(window.end)`):

```
salary            = the learned or stated salary (see "Salary"); null before one is known
bills (next)      = declared Bill occurrences after payday through the following payday
                    (same paid rule) + card bills due in that window (paid ones listed, not added)
after_salary      = available + salary − Σ unpaid next-window bills    (null with no salary)
```

A learned salary seen within the payday window before payday, on or before today, has **landed**: it
is already in money on hand, so it is shown (`salary_landed`) and not added again. A backdated read
(`as_of`) never uses a salary first seen after that day.

An overdue one-off Bill counts only in the current window, never again after salary. A card can have
a bill in each window (its closed cycle before payday, its running cycle after). Money coming back is
never added; a negative number is reported honestly. The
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

## Card bills (#558, `card_bills.py`)

A card bill is a Bill on that card (`BillDueResponse` with `kind = "card"`, `id` =
`card:<account_id>:<due_on>`, `recurrence` `none`): one amount and one due date, derived on every
read. The module only reads; it never writes a ledger row, a statement or a Bill.

- **Which cards.** Only live, confirmed `credit_card` accounts: an archived card or a discovered card
  not yet confirmed has no bill (AC10).
- **The cycle** (close day + due offset). From the card's own `ok` statements: the newest one's
  `period_end` anchors it, the latest day of month among its newest six closes is the close day
  (reapplied every month, clamped, so a 28 Feb close never drifts a 30th cycle), and `due_on −
  period_end` is the offset. With no `ok` statement (HDFC's are locked), from the statement **mail
  dates**: the newest mail (owner-local day, any status; a row with no card counts when the card is its
  issuer's only live, confirmed card) closed the day before it arrived, the close day is the most
  common such day among the newest six mails, and the offset is the issuer's usual gap (from its
  newest `ok` statement on any card), else 20 days. Such a due date is a guess: `due_approx` ("about
  <date>"). No statement and no mail: no cycle, no bill.
- **Spends** (`amount_minor`, the whole charge): posted, undeleted rows on the card — `expense`,
  `investment`, `family` sent add; a `transfer` adds only when its evidence reads as a debit (a wallet
  load); `refund` rows (cashback too) subtract. Income, family received and waiting rows are left out.
- **The closed cycle** (last close, strictly before today): an `ok` statement closed within 3 days of
  it gives its `total_due_minor` on its `due_on` (AC1); otherwise that cycle's spends minus refunds,
  due on close + offset, always `due_approx`. State `due`.
- **The running cycle** (AC2, AC3): spends minus refunds after the last close through today; state
  `running`, `closes_on` = next close, due = next close + offset. It rises as alerts book; ≤ 0 has no bill.
- **Paid** (AC4, closed cycle only): payments after the close through `min(today, due + 3 days)` cover
  it when any one kind reaches its amount — the card's own transfer credit legs, summed; or transfers
  from another account with `counter_account_id` = the card, summed; or a single bank debit (posted or
  waiting) to CRED or a card-bill payee (`hygiene.reads_card_bill`) of exactly the amount. Each kind is
  summed alone, so a credit leg and the bank debit of one payment never count twice. `paid_on` is the
  day it was covered; a paid bill is listed, never counted. A closed-cycle bill whose due date passed
  with no payment seen is dropped (Bills' rule: overdue counts as paid).

`bills_for(today, through)` returns every bill due from today through `through`, paid ones included;
`service.get_overview` calls it once (through the following payday) and splits it by payday.

## Salary (#558, `salary.py`)

The salary "after salary" adds, kept on `finance_settings` (`salary_minor`, `salary_seen_on`,
`salary_stated`; a read never creates the row). HDFC sends no salary-credit mail, so it is **learned**
from the daily balance notices (`capture/balance_notice.py`, see "Bank balance notices"), or **stated**
by the owner telling the Assistant (`finance.set_salary`, undo `finance.restore_salary`). One rule
picks which wins: a learned salary replaces a learned one seen on the same day or later; a stated one
replaces anything (dated the day it was told); a learned one replaces a stated one only when it landed
after the day it was told (a later payday's rise; an older backfilled rise never overrides the owner).
There is no ledger row and nothing to fill in. With no salary, `after_salary.available_minor` is null
and the page and the Assistant say "waiting for the first payday".

## Card names (#563, `card_names.py`)

A card capture creates is named after its bank ("HDFC Bank Credit Card", `capture/accounts.account_name`),
its **default name**. Three things give it a real one; any other name is the owner's and is never
overwritten:

- **Its own mail.** `name_from_subject` (pure) reads a subject that names the product: the capitalised
  words just before "Credit Card", without a leading "Your" or the word "Bank", with the bank's short
  name kept once ("Your HDFC Bank - Regalia Gold Credit Card Statement" → "HDFC Regalia Gold",
  "Your HDFC Bank - Swiggy HDFC Bank Credit Card Statement" → "Swiggy HDFC", "… Your Tata Neu Plus HDFC
  Bank Credit Card xx1308" → "Tata Neu Plus HDFC", "Amazon Pay ICICI Bank Credit Card Statement …" →
  "Amazon Pay ICICI"). A subject naming only the bank ("Transaction alert for your ICICI Bank Credit
  Card", "… via Credit Card **1308") names nothing. After every email pass
  (`processor.run_after_sync`, right after the card statement pass; committed on its own, a failure is
  logged and rolled back) `name_cards_from_mail` names each **live, confirmed** credit card still on
  its default name from the newest naming subject among its own mail: the source records of the
  statements attached to it plus those behind its rows (capture candidates on the card or booked to
  one of its transactions). Another card's mail never names it.
- **The bell.** `sync_card_name_bell` keeps one `card_name` item per live, confirmed card still on its
  default name: "What do you call HDFC Bank Credit Card ••6148?", `parsed_data` `{account_id, name,
  last4, institution}`. It runs after the naming pass and after `service.create_account` /
  `update_account`. The item is answered in place by `PATCH /accounts/{id}` `{name}`; it resolves
  itself (`approved`, `resolved_by: "system"`) once the card's name changes (by mail or the owner), or
  the card is archived. The owner's dismissal sticks (never re-raised). Archived and discovered cards
  are never asked about. **No new item for a card a `pending` card statement may yet name** (its own,
  or one not tied to a card yet at the same bank; after the #2 requeue a few attach per sync), so the
  owner is never asked and then has the question taken back; another bank's queue holds nothing.
  Creating or updating an account runs the whole naming pass (mail first, then the bell), so
  confirming a card its statement names names it without a question. The subject reader stops at
  sentence words read backwards from "Credit Card" (Your, On, For, To, …), so a Title Case alert
  ("Payment Received On Your HDFC Bank Credit Card") names nothing, and keeps a multi-word bank once
  by its first word ("Kotak Royale Signature"). Rank 4 with the Money account questions (`suggestions/card_name.py`); it is
  never approved (`409 opened_not_approved`) and never opens a chat (`409 answer_in_bell`).
- **The Assistant.** `finance.rename_account` (see Assistant surface).

## Wallets (#544)

A `wallet` account is any prepaid balance the owner spends from: a FASTag, the Amazon Pay
balance. `wallets.py` is the read side (`GET /api/finance/wallets`): every live wallet with
this month's net spend from it and its balance. **The balance is derived on read**: `None`
until the owner states one (an account PATCH stamps `balance_as_of`), then the stated balance
moved by every live, non-waiting row on the wallet that came after it (dated after the
statement's owner-local day, or that day and created after it). Spending, transfers out and
investments lower it; refunds, income and transfers into it (`counter_account_id`) raise it;
a row dated before the statement is already in it, so re-reading old mail never moves it.
Edits, deletes and restores follow with no bookkeeping, and capture never writes a wallet's
`balance_minor`. The accounts list returns a wallet's current balance, so a re-typed balance
starts from the number shown. A wallet never counts in Available or money on hand.

**Amazon Pay capture.** Amazon Pay's own mail (DKIM `amazonpay.in`, `trust.wallet_signer`) may
book only the Amazon Pay wallet, never a bank or card account; `sender_class` still calls the
domain a merchant. The wallet is created on first use ("Amazon Pay", confirmed at once, no
balance) and the owner's own "Amazon Pay" wallet is reused, never duplicated.
- A "payment … successful" or "Paid to" mail is an Expense on the wallet. A mail that names
  another instrument (UPI, card, bank account, Pay Later, EMI) and not the balance is left to
  that instrument's own alert; failure wording or an unproven amount is evidence only. A top-up
  ("add money", "added to your Amazon Pay balance") never books on the wallet.
- A refund or cashback "credited to your Amazon Pay balance" is a refund on the wallet
  (cashback flagged, no Head). **These mail formats are unverified**: no real sample exists and
  the tests use synthetic bodies.
- A bank or card debit that loads the balance ("Amazon Pay balance", "add money", "wallet
  load" naming Amazon) becomes a Transfer into the wallet (`counter_account_id`), shown as
  Moved between yours, while a live Amazon Pay wallet exists; a plain "AMAZON PAY" purchase
  descriptor stays spending (`own_money._wallet_load`).
- **One row per payment.** A bank or card charge of the same amount within `PAIR_WINDOW_DAYS`
  that names Amazon Pay, or shares a distinctive word with the merchant (IRCTC APP. / IRCTC WEB),
  folds into one row in either arrival order: the bank or card account wins and the Amazon mail
  stays as evidence. This is the one related repeat that merges automatically (every other
  asks); fold only happens when the wallet row is posted and the bank account confirmed. A
  same-amount match with no name match raises `possible_duplicate` on the newer row only when
  nothing tells the two apart: one side names no payee of its own (blank, a code, or only a
  gateway such as Amazon or PayU). Two sides that each name a different payee (IRCTC on the
  balance, MAX HEALTHCARE INST on the card) are two payments and never ask
  (`amazon_pay.tells_apart`; `requeue-v6` posts rows that asked before this). An Amazon
  mail never merges into a charge that already has one, so two same-amount payments stay two rows.
- An unmatched wallet payment's evidence reads "From your Amazon Pay balance — no bank or card
  charge matched this payment." Receipts (e.g. IRCTC) enrich a wallet expense like a bank debit.
- Fetch: `amazonpay` is in the payments/wallets sender group, and each connected owner gets one
  re-read of Amazon Pay mail over the import window (`gmail_service.reread_amazon_pay`, marker
  `finance_import_cursors` source `amazonpay-reread`, watermark `page:<token>` then `done`),
  after the backfill is done; stored message ids are skipped.
- Known edges: answering that a payment is not separate on a *bank* row that asked about a wallet row deletes the
  bank row, so the payment stays on the wallet; after a fold the merchant reads as Amazon's
  descriptor, so a second alert from the same bank may ask whether it is a separate payment.
- Money shows a Wallets block under the Loan block (hidden with no wallet): each wallet's month
  spend, its balance or "Set balance", and "Not part of Available".

## Bills (#519)

A **Bill** is a declared charge: `none` (one-off), `monthly` or `yearly` recurrence. A yearly Bill
reapplies its anchor's month and day every year (a 29 Feb anchor is the 28th in a common year and the
29th again in a leap year) and reserves money only when its anniversary falls inside the payday
window. A card's annual fee is a yearly Bill whose `account_id` is that card.

**Payee auto-attach (derived, no linking step).** A Bill may carry a `payee_match_key` (the
`normalize.payee_match_key` form, stored as given: the detector's key must survive verbatim, and a key
under three characters is refused). The Expenses that *pay* a Bill are derived on every read
(`service.bill_cycle_payments`): posted, undeleted `expense` rows (never a refund, a `needs_review`
row or another type) whose payee key (counterparty, else merchant) equals the Bill's key, dated in the
Bill's **cycle**: after one period before the occurrence (a month; a year for yearly) up to today. A
payment dated exactly on the previous occurrence paid the previous cycle. A Bill with no key has no
payments. Nothing is stored; `BillResponse.paid_on` is the latest such payment.

**Card bills are Bills (#558).** A credit card's next bill is a Bill on that card, derived on read and
never stored or typed (`card_bills.bills_for`, see "Card bills"); it rides in the same `bills` list as
the declared ones (`kind = "card"`).

**Tracking-only reservation.** A Bill reserves money for Available only inside the payday window and
only until its current cycle has an attached payment; once one attaches the Bill stops reserving (and
leaves the Available `bills` rows), because the money has already left the account or sits in the
card's bill. An unkeyed Bill keeps the v1 rule (a passed monthly/yearly occurrence is assumed paid; a
passed one-off is still owed). Known limit: a payment made late for the *previous* cycle but dated
inside the current one is read as the current cycle's.

**Setting the payee and card by hand (#534).** The Bill form in Money settings has a Payee field (the `payee_match_key`; blank means none) and a Card or account select (cards first, then the owner's other accounts; "No card" means none). Create sends both when set; edit pre-fills them and sends `null` for a cleared one, which the API accepts as clearing.

**Suggested Bills.** `GET /bills/suggestions` (`service.suggested_bills`) lists the recurring
detector's payees (monthly, yearly and the likely-yearly single charges) that no Bill tracks (any Bill
with the key, paused included). Each carries what a one-tap create sends: name, amount (the typical
amount), recurrence (`monthly`, else `yearly`), `due_on` (one cycle after the last charge) and the
payee key. Money settings shows them above the Bills card ("Looks like Netflix ₹499/mo — track it?").
Each suggestion also has **Not a bill**: `PUT /bills/suggestions/{payee_key}/dismissal` stores a
`finance_dismissed_suggestions` row (unique per owner and `payee_match_key`; repeating it is a no-op)
and `suggested_bills` never offers that key again, a card's annual-fee suggestion included;
`DELETE` on the same path is the undo (the settings drawer's toast). A card's annual or
renewal fee read from its statement (#528) is also a suggestion: a `yearly` Bill named "<card> annual
fee", `account_id` set to the card, due one year after the fee line's date, with `account_id` on the
suggestion so the one-tap create attaches it. A card with any yearly Bill (paused included) is
tracked and gets no suggestion.

`renewal_prompt` (`on` | `never`, #521) is writable through `POST/PATCH /bills`, the Money settings
Bill row's "Ask before it renews" toggle (recurring Bills) and `finance.set_bill` (`renewal_prompt`);
the daily renewal job reads it (see "Renewal prompts"). Stopping a Bill, setting it to `never` or
deleting it retires its pending renewal prompt.

## Renewal prompts (#521)

"Worth renewing?" before a Bill renews. `renewal.py` holds the three halves.

- **The gate** (`renewal_gate`, pure, table-tested). Only monthly and yearly Bills, and only from
  7 days before the renewal (`LEAD_DAYS`) to the day itself. **Yearly Bills and card annual fees
  always prompt**, once a cycle. **Monthly Bills** prompt at most once every 90 days
  (`MONTHLY_COOLDOWN_DAYS`, measured from the last raise) and only when value looks doubtful: the
  cycle's ledger shows got back below paid (`value_below_cost`; a Bill with no tracked value that
  was paid counts), or there are no attached payments or use this cycle, but only once the Bill has
  had at least one cycle of attached payments before this one (`no_use`, the cold-start rule: a new
  Bill's silence means nothing), or this cycle's price (the latest attached payment, else the Bill's
  amount) is above the previous cycle's latest payment (`price_up`). One-off Bills never prompt.
- **The raise** (`raise_due_renewals`, called by the scheduler's `finance_renewals` job, hourly at
  :35, acting in each owner's local `LOCAL_HOUR` = 9:00). Idempotent per (Bill, cycle): the cycle is
  the day the Bill renews on, and any item for that key (pending or answered) stops a second raise.
  First retires pending items whose Bill stopped, was set to `never`, or whose renewal day passed.
- **Delivery.** The Bill's `renewal_prompt` is the owner's consent, so this is an **owner-declared
  reminder** like a task reminder: it is not gated by the coach push ladder
  (`settings/push.py`, `may_initiate`) and adds no `Initiation` class. It writes one
  `finance_renewal` bell suggestion (`parsed_data`: `bill_id`, `cycle`, `bill_name`, `amount_minor`,
  `recurrence`, `reason`, `raised_on`) and one `notifications.schedule` row (kind `finance_renewal`,
  `ref_id` `<bill_id>:<cycle>`, deep link `/?suggestion=<bell item id>`) that the dispatcher sends to the existing push
  channels. Never prepended to a chat reply (Ruling 20): opening is the owner's tap.
  The web app follows the link by opening that item exactly as the bell does (the same `open`
  call, then the Conversation), strips `?suggestion=`, and on a stale or gone item (409/404) just
  refreshes the bell.
- **Opening** (`POST /api/conversation/suggestions/{id}/open`, like `finance_review`) seeds an
  assistant message ("Worth renewing?", no Bill name in it) and the `finance.renewal` Pane (the Bill,
  its value ledger, this cycle's payments, the four answers); idempotent per (Bill, cycle). 409
  `already_resolved` when the Bill stopped or the prompt was answered. The per-turn context block
  (`turn_context.build_active_renewal`) carries the Bill, `value_label` (#520), the payments and the
  owner's money values (#518), with the name and values fenced as untrusted data.
- **Answers** are the Pane's `answer` action, the hidden `finance.answer_renewal`
  (`{bill_id, cycle, answer}`), each undoable through the hidden `finance.restore_renewal`: **Keep**
  resolves this cycle; **Cancel** stops the Bill and reminds the owner to cancel with the provider
  (only tracking stops); **Not now** resolves it, so it is silent until the next cycle (a monthly
  Bill is further held by the quarter limit); **Don't raise again** sets `renewal_prompt` to `never`
  (turn it back on in the Bill's settings). In words, the Assistant uses `finance.set_bill`
  (`active=false`, `renewal_prompt="never"`). The item resolves `approved` (Keep, Cancel) or
  `dismissed` (Not now, Don't raise again) with `parsed_data.answer`.

## Value links and the Bill value ledger (#520)

A **value link** says "this Expense saved or earned ₹X thanks to this Bill". Strategy: **only the
owner's manual links are stored** (`finance_value_links`: `bill_id`, optional `transaction_id`, `kind`
`saved`|`earned`, `amount_minor` > 0, `occurred_on`, `note`, `derived` (always false on stored rows),
`deleted_at`; owner-scoped, a soft-deleted Expense drops its link from every read and restoring it
brings it back). Everything derived is **computed on read** and never written, so there is nothing to
keep in sync and nothing to go stale:

- **Benefit rule** (`FinanceBill.benefit_rule`, writable through `POST/PATCH /bills`, the Money
  settings Bill form and `finance.set_bill`): `{"kind": "percent_off", "rate": 0.10,
  "payee_match_key": "pantaloons"}`. Every posted, undeleted Expense (refunds subtract; a cashback
  credit is not a return) in the cycle whose payee key (counterparty, else merchant) equals the key
  derives `saved = amount / (1 - rate) - amount` at My share, rounded to the paisa. A refund of such a
  purchase takes its saving back; the total never goes below zero. Writes also accept `"payee"` (words)
  in place of the key; an empty rule clears it; `clean_benefit_rule` refuses a rate outside (0, 0.9].
- **Card cashback:** cashback-flagged credits (#527) on the account of a **yearly** Bill whose
  `account_id` is the card count as `earned` by that fee Bill, dated in the cycle.
- **No double count.** One manual link per Expense (linking again replaces it). A derived entry
  for an Expense that has a manual link to the *same Bill* is dropped, so the owner's amount wins:
  hand-correcting a rule's saving or a cashback credit never adds to it.

**The ledger** (`bill_value.bill_value_ledger`, pure: no DB, no clock) for a Bill's current cycle (the
same cycle as `bill_cycle_payments`: after one period before the next occurrence, up to today):
`paid` (that cycle's attached payments at My share), `saved`, `earned`, `got_back` = saved + earned,
`net` = got back - paid, `last_used_on` = the latest day value came back this cycle (null when none).
`BillResponse.value` carries it (null while the Bill neither paid nor gave anything back); Money
settings shows it as a line under each Bill and `finance.summary`'s `tracked_bills[].value_label`
carries it as prose for chat ("paid ₹2,500 · got back ₹3,100 (saved ₹2,000, earned ₹1,100) · net
+₹600 · last used 12 Nov"). No new view id and no new tool. **Card statements (#528):**
For a card's yearly fee Bill, `service.bill_value_for` reads `card_statements.card_facts` and passes, through `bill_value_ledger`'s `extra_earned` and `extra_paid`, only the lines no captured Expense already is (`captured_transaction_id` unset): statement-only cashback is earned, statement fee lines (annual, late, GST) are paid. Captured ones are already flagged credits or attached payments, so nothing counts twice.

**Surfaces.** `GET|PUT|DELETE /transactions/{id}/value-link` (PUT `{bill_id, kind, amount_minor,
note?}`); the transaction drawer's "Saved / earned with…" row (`ValueLinkRow`: a Link-to-task style
picker of active Bills with kind and amount, with an undo toast). `finance.update_expense` takes
`value_from` (Bill name or id; `""` unlinks), `value_amount` (rupees) and `value_kind` (`saved`
default | `earned`); its undo carries the previous link (or `value_from: ""`). `finance.set_bill`
takes `benefit_percent` (0 clears) and `benefit_payee`; either alone edits that half of an existing
rule. Deleting a Bill deletes its links.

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

Wallets ride on `finance.summary` too (`wallets`: one line per wallet from `wallets_summary`, quoted through `untrusted`; `wallets_label`), so "how much is in my Amazon Pay" and "what did I pay from it this month" need no new tool. The spend is for the asked month (`as_of`, "in October 2026" when it is not this month), reads "₹50 back" when refunds and cashback outweighed spending, and an unconfirmed wallet says "(not confirmed yet)"; the balance is always the balance now.

All discoverable (none core; ADR-0042/0043/0049), all trust-routed, all writes undoable:

- `finance.summary` (read) — the itemised Available read; emits the `finance.overview` View and, from
  the same ledger read, the `finance.trends` View (#328). Trends rides on the summary so the tool
  catalog stays small (ADR-0042/0043). An explicit `as_of` freezes both the
  Available window and the trends current month. Adds `available_label`, `window_label` and
  `month_spend_label` so the model quotes Indian-grouped prose instead of raw paise. A
  `probably_spending_label` ("probably ₹42,000 more across 3 waiting payments — an estimate, not in
  Spent", null when nothing qualifies) is the estimate: the model says "probably" and never adds it
  to Spent. It also carries
  the month cash flow (`cash_flow`, the same read as `GET /month`) with `invested_label`,
  `income_label`, `moved_label` and `family_label` ("₹20,000 sent · ₹5,000 received") (Spent is
  quoted once, as `month_spend_label`), so "how much did I
  invest" and "how much did I spend" come from the same ledger as the screen. Available never adds
  the salary; `after_salary` does (#558), and `after_salary_label` ("₹2,93,080 left after salary on
  29 Dec, once ₹1,20,000 of Bills due by 29 Jan are set aside", or "after salary: waiting for the
  first payday") is what the model quotes for "can I afford next month's bills?" — the same sum the
  `finance.overview` Pane and the Money page show. The cash flow's income is money already received. It also carries `holdings`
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
  the merchant as the platform; `family` with `flow` `out` (default) or `in` for money received),
  date, One-off, account and optional task link; re-renders Available; undo soft-deletes the row.
- `finance.update_expense` (write) — correct any of those fields, plus `counterparty` (a changed
  title/Head/tags/type/amount marks the row `user_edited`); setting `family` keeps the row's side
  (`flow` is schema-hidden: only the undo sends one, tool surface budget);
  undo restores the prior values, including My share when the type changed and a family row's
  side. It is also how the
  Assistant **answers a Money question**: `answer` picks one of the row's `review_options` by label
  (loosely; "mine"/"not mine" map to an account question's two answers) and applies exactly the
  Money screen's one-tap PATCH (`patch` + `status: "posted"`, validated as `TransactionUpdate`); the
  owner's own words are an ordinary correction posted with `status: "posted"`. `for_payee: true`
  makes the answer also "for this payee from now on" (below).
  - **No id means the open Pane's row**, resolved server-side from the active Panel Set — but only
    while that row still waits and was not already written this turn (the Pane only moves on once
    the turn is persisted). Otherwise it is a model-readable error naming the row and the next open
    question's id, so a second "and the next one…" in one turn cannot land on the row just answered.
  - **"Not mine" is never applied from chat.** It archives the account and soft-deletes every row
    waiting on it, and from free text it is the model's reading of the owner — or of text an email
    put in front of it. The tool writes nothing (`needs_clarification`), renders the Pane again
    and asks the owner to tap its "Not mine" chip; that tap (the hidden `finance.answer_review`,
    reachable only through the Pane's action, never as a model tool) is the confirmation. One tap
    on the control that already exists, rather than a second confirmation card through trust's
    destructive tier, which would also have stopped every one-tap answer in the Pane.
  - On a row that was waiting, the result renders `finance.review` for the next open question (or
    the row settled) and carries `next_question`/`open_count`. The summary says what the patch did
    (never the label), and the marker message is the deterministic "Answered the Money question".
  - The undo is the hidden `finance.restore_review`: each row's state before **and after** the
    answer (every PATCH field, deleted, `user_edited`, `trip_opt_out`), plus every row waiting on
    the account and the account itself when the answer settles an account question. A field is put
    back only while it still holds what the answer wrote, so a later edit survives; an account the
    owner touched since (its discovered/archived state or a settings field — name, institution,
    last-4, kind — differs from what the answer left) is left alone, and so is its rows' waiting
    state. An automated balance update is not the owner acting and never blocks the undo. The undo
    reports `restored` (anything put back; the thread says "Couldn't undo" otherwise),
    `rows_restored`, `rows_kept` and `account_restored`. No new visible tool: the tool surface stays
    at its ADR-0042 budget.
- Payee rules have no standalone Assistant tool: they are taught from a correction ("always for this
  payee", #357) or from a Money answer (`for_payee` on `finance.update_expense` / the Pane's
  `finance.answer_review`, #522; see "Money questions in the bell and the Conversation").
- `finance.set_task_cost` (write) — set or clear a task's Planned cost and read Actual/variance; undo
  restores the previous plan.
- `finance.set_bill` (write) — create, change or stop a Bill (#519): `bill_id` or `name` finds it
  (none found: creates, needing name, `amount` in rupees and `due_on`), plus `recurrence`
  (`none`|`monthly`|`yearly`), `payee` (words, turned into the payee key; `""` clears), `account_id`
  (a card, for its annual fee) and `active` (false stops it). Undo is the hidden `finance.restore_bill`
  (removes a created Bill, or puts every field back). `finance.summary` returns `tracked_bills` (every
  Bill, paused too, with next due date and `paid_on`) so the model has ids.
- `finance.rename_account` (write, #563) — `{account, name}`: rename one live account or card
  ("call ••6148 my Millennia card"). `account` matches the last 4 digits ("6148", "••6148",
  "xx6148"), then the exact name, then part of "name ••last4"; an ambiguous or unknown match is an
  error naming the choices. The write is `service.update_account`, the same as
  `PATCH /accounts/{id}` (so it confirms a discovered account and resolves the card's `card_name`
  bell item). Undo is the hidden `finance.restore_account_name`, which puts back only the name.
- Hidden undo adapters: `finance.delete_expense`, `finance.restore_expense`,
  `finance.restore_bill` and `finance.restore_account_name` (never on the model's tool list).
- `finance.update_expense` also takes `value_from` / `value_amount` / `value_kind` and `finance.set_bill` `benefit_percent` / `benefit_payee` (#520, see Value links).
- **Money units:** every money argument in a Capability schema is documented and accepted **in
  rupees** and converted once through `money.rupees_to_minor` (grouping separators tolerated); storage,
  REST and the ledger are integer paise. Every read the model might quote carries a pre-formatted
  Indian-grouped label, so paise never leak into prose.

## Purchase comments become money values (ADR-0048 addendum)

The Expense's `note` is the owner's **Comment** (multi-line in the drawer; stored as written,
only trimmed). When an owner-written Note is created or changes (REST, `finance.log_expense`,
`finance.update_expense`; email-derived rows are excluded), `service` marks the row via
`money_values.mark_note_changed`, and after the commit a cheap structured LLM task
(`ai/money_value_extractor.py`) decides whether it states a durable spending value. If so a
`money` Memory (`source=finance_note`, ref = this Expense) is saved automatically; a changed
Note rewrites it, a cleared or ordinary one forgets it; ordinary comments produce nothing.
A Note is never lost to a slow or failing model call (the work is post-commit and swallowed).
Deleting the Expense (`service.soft_delete_transaction`, so the router, `finance.delete_expense`
and capture merges alike) forgets its active value; restoring it (`restore_transaction`) brings
back exactly the values that delete forgot, matched by `forgotten_at == deleted_at`. A value the
owner forgot themselves (the receipt's X) before the delete stays forgotten (#532).
See `domains/memory/README.md` for the Memory side.

- Transaction responses carry `remembered: {id, text} | null` (the active linked Memory). The
  drawer shows "Remembered: ..." under the Comment; its X forgets through `DELETE
  /api/memories/{id}` with an undo toast (`POST .../restore`). After a save that produced a
  new value the drawer stays open so the receipt is seen.
- Advice context for the Assistant (`money_values.advice_context`): `finance.log_expense`
  results add `money_values` (all money values when there are at most 8, else those matching
  the Head/tag/payee words). `finance.summary` and `finance.list_transactions` are tagged with
  the Money memory domain instead (#552, ADR-0060), so the turn's first one carries every
  Money memory and neither repeats them as `money_values`. All three add
  `usual_prices` (`{scope: head|tag|payee, label, median_label, median_minor, count}`: the median
  My share of the owner's posted Expenses in that scope, newest 200, at least 2 of them;
  `log_expense` leaves the new row out of its own baseline; `summary` gives the three biggest
  Heads; `list_transactions` uses the `head`, `tag` and `query` filters, query read as a payee).
  The median stays proven-only; `skipped_waiting` counts the scope's `needs_review` expenses it left
  out, and the Assistant states it when non-zero ("usual ₹2,000; 4 waiting payments not counted").
  No new tool: output fields only, so the tool-surface budget is unchanged.

## Money questions in the bell and the Conversation

A row the code cannot settle asks a **Money question** — its `review_question`, or, for rows
waiting only on a Discovered account, one question for the account. `review_queue.open_questions`
derives the open set from the ledger (a plain-column read); nothing else stores it.

**One question per payee** (a *payee group*): waiting rows with the same payee key
(`payee_key_of`) on the same side of the money flow, not edited by the owner, whose question is a
type question — two or more answers, each only reclassifying the row (type, Head, tags, title:
what a payee rule learns; e.g. "₹X from V KAMESWARA RAO — spending, family or money moved?",
`card_unknown` "Paying your Utkarsh card?") — are one row question. Its key (`ref_id`) is the
group's oldest row, so it holds as newer rows join; it shows its newest row, sits at that row's
place in the order, and `waiting_count` / `member_ids` are its rows. Questions about one payment
(a duplicate, the amount, which account, did it go through, a promo) never group, and the queue,
the bell's `queue_remaining` and the Pane's `open_count` count questions, so a group counts once.
Any member row opens the group's question (`question_for_transaction`). Question
wording and options are capture's (`capture/`), consumed here as data, so a new option (or a new
type such as `family`) needs nothing from this flow. Capture drops a model answer whose patch is
empty (its label would claim an effect the tap does not have); code's own "Yes, it's mine"-style
answers keep their empty patch.

- **The bell carries a few** (`review_bell.sync_review_bell`). A ledger write that can stage,
  answer, remove or re-key a question — `create_transaction` (when it stages),
  `update_transaction` (only when status, account, review fields, amount or date change on a
  waiting row; a note never marks), `soft_delete_transaction`, `restore_transaction`,
  `update_account`, `apply_rule_from_transaction` and `undo_rule_application` — **marks** the
  session (`review_bell.mark_review_bell_stale`), and one reconcile runs just before that
  transaction commits (`core.db.add_pre_commit_hook`, run by `JarvisSession.commit`, in a savepoint
  whose failure is logged, never a ledger failure). A capture pass staging 1,500 rows therefore
  pays one reconcile per commit, not one per row. Every capture path (staging, accept/ignore,
  investments pairing, own-money pairing, receipts) goes through those service functions, so
  capture needs no bell call.
  - One item per question, keyed `(ref_type, ref_id)` — the account for an account question
    ("Is HDFC Bank ••9556 yours? 44 payments wait on this."), the row otherwise (its question; a
    payee group adds "…and 23 more for this payee.").
    Re-running never duplicates; a stray duplicate is resolved. A question that comes back (an undone
    answer, a restored row) re-opens the item the system resolved for it.
  - **Anti-flood**: at most `MAX_MONEY_ITEMS = 3` pending. Account questions are always raised
    (few, and each unblocks every row on the account); row questions fill the remaining slots in
    review order (newest first). A raised item keeps its slot until it resolves (no churn). Every
    item carries `queue_remaining` (open questions not in the bell) for the bell's single
    "N more on Money ›" row, which opens Money's "Needs a look". Money items sort after everything
    else in the bell, account questions first, so the coaching agenda keeps the top and the coaching
    cap (`MAX_PENDING_COACHING`, coaching types only) is untouched.
  - An item whose question is gone is resolved by the system (`approved` when answered,
    `dismissed` when its row or account went away; `parsed_data.resolved_by = "system"`). An item
    the owner dismissed ("not now") is not raised again for that key; the question stays on Money.
    Rows waiting on an **archived** discovered account's question are not open questions.
  - Items are opened, never approved (`409 opened_not_approved`).
  - **Android** shows `finance_renewal` and `finance_review` with a readable label and an Open
    button (no Approve, no Dismiss) that calls the open route and shows the conversation; a
    `finance_renewal` push (url `/?suggestion=<id>`) does the same. `statement_unlock` is
    answered in the bell (a value never goes to chat); opening it is refused (`409 answer_in_bell`).
- **Opening is a Conversation** (the bell only pulls). The bell item (`POST
  /api/conversation/suggestions/{id}/open`) and a Money "Needs a look" row (`POST
  /api/conversation/finance/transactions/{id}/review`) seed the same assistant message with the
  `finance.review` Pane: the row (amount, date, account, payee, title, Head, type, tags, place), its
  account, the question with its options as one-tap chips, how many rows wait (account questions)
  and the evidence headers with "Open in Gmail". Idempotent while that question's Pane is on screen.
- **Email text is data, never prompt.** Payee, title, account name, question and answer labels are
  email-derived — a verified bank still relays a UPI payee name the sender chose. The seed message
  (persisted as the assistant's words and replayed every turn) is deterministic: only the proven
  amount, the date and the count. The per-turn `MONEY QUESTION OPEN` block
  (`app/ai/turn_context.py`) puts code's facts (ids, amount, date, type, count) and the guidance
  outside an `<email-data-<nonce>>` fence (a fresh tag every turn), and the email values inside
  it, each run through `capabilities.finance.untrusted`: capture's delimiter-safe sanitiser, then
  every angle bracket — ASCII, fullwidth and look-alikes — and `&lt;`/`&gt;`/numeric entities
  replaced, then capped. The fence is announced as untrusted, and only the data is ever truncated.
  Capture's shared sanitiser also strips a delimiter tag with a long run before its `>` or none at
  all. Tool results quote email text only through `untrusted` too.
- **Answering** lands on `update_transaction` exactly like the Money PATCH, so `user_edited`, payee
  rules (rows the owner edited are never overwritten by a rule re-apply), totals, the account
  confirm/disown and the bell's resolution behave identically. A tap is the Pane's `answer` action
  (`finance.answer_review`); a sentence is the Assistant's `finance.update_expense` (above). Each
  answer moves the Pane to the next open question. Trust: the owner editing their own ledger in a
  conversation they opened is a `write` (auto-applies, undoable); removing an account needs the
  owner's tap (above).
- **Answering "and for this payee from now on"** (#522): `for_payee: true` on `finance.answer_review`
  or `finance.update_expense` (an `answer`, or own-words fields with `status: "posted"`). The answer
  applies as above; the row then becomes a payee rule via `apply_rule_from_transaction`, learning
  the rule fields the answer actually changed (Head, type, tags, title; none changed = the server
  default, the owner confirming the row as it stands). The other rows of its payee group (above:
  never an account question, never a question about one payment) are filled and posted by the rule
  application itself (a status-only update, which never sets `user_edited`); a waiting row the owner already edited
  is left to its own question (and not counted). It is refused (model-readable, nothing written) on an account
  question, a row with no payee key, a row that is not waiting, or an edit that does not post it.
  The summary never echoes the payee. **On a payee question `for_payee` defaults on**, group or not:
  left unset, an answer that posts a row whose question is a payee (type) question teaches the
  payee and answers the rest of the group (the siblings are the group's other rows,
  `capabilities.finance.payee_waiting_ids`); a lone question teaches the rule and re-applies it
  to the payee's posted rows. `for_payee: false` answers that payment alone. Account questions and
  questions about one payment never teach by default (opt-in, and an account question refuses).
  **Own words post**: on a row under a payee question, `finance.update_expense` with a Head, type,
  tags or title and no `status` implies `status: "posted"` (it is the answer); per-payment and
  account questions still need an explicit post. The Pane's payload carries `can_teach_payee`
  and `payee_waiting_count` (the group's other rows), and the transaction's `payee_question`; it shows an
  "Always for {payee}" toggle, on by default exactly when `payee_question` (the tap then sends
  `for_payee` explicitly), with "{n} more from {payee}" beside the chips when others wait; the
  seed turn and the "Next:" line say "{n} more from the same payee", and the `MONEY QUESTION OPEN`
  block states the count and the default (code fact, no payee name). Android only lists the bell
  item, so it gets the group through the body text. ONE undo reverts it all: `finance.restore_review`
  takes an optional `rule_undo` token (the rule's own undo, run first), and the snapshot taken
  before the answer includes the resolved siblings, so each is put back only while it still holds
  what was written. Bell cap and order are unchanged.
- **Money keeps no parallel answering UI.** A "Needs a look" row shows its question with
  "Answer ›", which opens the review; the row itself still opens the drawer (the row's detail,
  evidence, every field, delete). Saving a waiting row in the drawer still posts it — it is the
  row's editor, not a second question UI. The Pane lives beside the Conversation at `/` (a
  workspace route shows the workspace, not the Panel Set), so opening navigates home; Money first
  writes its month and filter into the history entry, so Back returns to the same view. "Needs a
  look" lists every waiting row (it is not month-scoped) and its count is the all-months total.
- **The Spent tile has one waiting button.** It opens the waiting feed filter; its label is
  `probably + ₹X waiting on you` (the estimate, `data-testid="money-probably"`, a title saying it is
  an estimate) when `probably_spending_minor > 0`, else `+ ₹X waiting on you` when `needs_review_minor`
  > 0, else nothing. It is a quiet text button, never styled or summed like the Spent figure.

## Endpoints (`/api/finance`, JWT, owner-scoped)

- `GET /overview` — Available + components + window + accounts + bills due (declared and card bills) + planned tasks + month spend (`month` also carries `probably_spending_minor`/`_count`) + `after_salary` (#558).
- `GET /loans` — the owner's open loans and the total owed (#541, see "Loans").
- `GET|POST /accounts`, `PATCH /accounts/{id}` — bank/credit-card/investment/loan balances with
  `discovered` and `balance_as_of`; any PATCH confirms a discovered account; archive rather than
  delete (archiving takes its captured rows out of the totals; un-archiving restores them).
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
  `review_options`, `user_edited`, `evidence_count` and `flow` (family rows only); POST/PATCH accept
  the editable ones.
- `GET /transactions/{id}/evidence` — the source records behind a row:
  `{id, source, kind, sender, subject, received_at, summary, url}`, never the raw body. `url` opens that exact email in Gmail (`https://mail.google.com/mail/?authuser=<connected finance address>#all/<Gmail message id>`; the RFC 822 Message-ID is not stored, so `#all/<id>` it is) and is null for non-Gmail sources or when no Gmail connection exists (built in `capture/evidence.py::gmail_message_url`). A merged row's two legs each carry their own link. `kind` comes
  from the extraction kind stored on the record (`bank_alert`/`upi_alert` → `bank_alert`,
  `card_alert`, `merchant_receipt`, `investment_confirmation` → `investment`, `statement`, else
  `other`); older records without one fall back to the candidate's account kind. `summary` is the
  record's header line ("HDFC Bank card alert · ₹3,883 · Sri Sita Rama Fuels"), else the parse note.
- `GET /month?month=YYYY-MM` (default: owner-local current month) — Spent (expense My share − refunds),
  Invested, Came in (income), Moved (transfers), and family money as **two** figures,
  `family_sent_minor` and `family_received_minor` (never netted: ₹50,000 to parents and ₹50,000
  back from a sibling are two facts, and a net ₹0 would hide both) — all posted rows only — the month's
  `needs_review_count` and `needs_review_minor` (total amount waiting on the owner), the separate
  `probably_spending_minor` / `probably_spending_count` estimate (never in Spent), spending `by_head`
  (with "Not sorted yet"), `invested_by_platform` (counterparty → merchant → account name, grouped
  on the payee key so "Zerodha Broking" and "ZERODHA BROKING LTD" are one platform shown under its
  most common spelling) and the top ten spending `top_tags` with their first/last day.
  **`moved_minor` sums transfer rows as they are**: a self-transfer seen from both sides must be one
  row (debit side, with `counter_account_id`) or it is counted twice — the transfer-pairing pass (T5)
  (`capture/own_money.py`, #355) merges both legs into that one row rather than booking two.
- `GET|POST /rules`, `PATCH|DELETE /rules/{id}` — payee rules
  `{id, match_key, label, head_id, direction, tags, title, created_at, updated_at}`; `match_key` is
  normalised on write and unique per owner (a duplicate, or a key with nothing identifying left, is a
  400); `label` defaults to the raw string given.
- `POST /transactions/{id}/rule`, `POST /rules/undo/{token}` — see "Always for this payee".
- `GET /trends?months=6` — monthly totals split into `recurring_minor` + `everyday_minor` +
  `one_off_minor` (they sum to `total_minor`; #517), the current month's by-Head split (each
  Head carries its own one-off part, plus a "Not sorted yet" row) and current-month totals. The
  per-Head split (with its own `recurring_minor`) keeps the All / Everyday / Recurring / One-off filter consistent across the chart and the list.
  It takes the feed's filter (not `month`/`status`): `head_id` (`none` = no Head), `account_id`,
  `one_off`, `direction` (comma list), `tag`, `q`, same names as `GET /transactions`, built from the
  same condition builder. The by-Head split and current-month totals follow it too. A `direction`
  intersects with spending (investment, transfer, income and family give all-zero months); a bad
  type is a 400. Each month also carries `probably_spending_minor`/`_count` (and the response
  `current_month_probably_spending_*`) under the same filters; `total_minor` never includes them. Each month's `total_minor` equals `GET /transactions?month=…&<filter>` `total_minor`.
- `GET|PUT /settings` — payday day and buffer (defaults 29 and ₹10,000), the home city override and
  the inferred one; a GET never creates a row. They carry nothing about statements (#543): no
  password, no identity, no question. Private facts are written through Memory (`PUT /api/memories/private`, `memory.remember`) or answered in the bell.
- `POST /unlock/fact` `{field, scope?, value}` → `{opened, still_waiting}` and `POST /unlock/password`
  `{account_id | cas_scope, password}` → `{opened, learned_format?, corrected_fact?}` — the bell's two
  answers (see "Statement unlock"). Neither echoes a value; a bad value is a 400 naming the field, and
  their 422s carry only `loc`, `msg` and `type`.
- `POST /unlock/reveal` `{account_id | cas_scope, format_id}` → `{value, missing}` — the password one
  tried format builds now, shown on tap (#547, see "Statement unlock"). `Cache-Control: no-store`.
- `GET /holdings` — `{as_of, total_value_minor, sources: [{kind, as_of}], holdings: [{id, name,
  isin, kind, units, value_minor, as_of, source_kind}]}`, grouped by kind then value.
- `GET|POST /bills`, `PATCH|DELETE /bills/{id}` — `next_due_on` is derived from the recurrence;
  `paid_on` is the current cycle's attached payment; `payee_match_key` and `benefit_rule` are writable; `value` is the cycle ledger (#520).
- `GET|PUT|DELETE /transactions/{id}/value-link` — the Expense's manual saved / earned link to a Bill (#520).
- `GET /bills/suggestions` — Suggested Bills from the recurring detector (#519).
- `PUT|DELETE /bills/suggestions/{payee_key}/dismissal` — "Not a bill" and its undo (#533).
- `GET|PUT /tasks/{task_id}/budget` — Planned, Actual, variance, linked expenses; PUT null clears.
- `GET /review`, `POST /review/{candidate_id}/accept`, `POST /review/{candidate_id}/ignore` — the
  capture review queue; accept optionally overrides the suggested Head.
- `GET /gmail/connection` (includes `extraction: {pending, processed}` for "Reading N of M"),
  `GET /gmail/connect`, `DELETE /gmail/connection` — the
  Gmail connection (below). The OAuth callback is `GET /auth/google/finance/callback` (no `/api`).
Every write emits the typed `finance` effect (`EffectResource.finance`); the client maps it to the
whole `["finance"]` query-key family.

## Recurring payees (derived, #524)

A payee is **Recurring** when its posted history shows a monthly or yearly cadence at a similar
amount. It is derived on every call from the payee match key (counterparty, else merchant, through
`payee_match_key`, so spellings of one payee meet); nothing is stored on a transaction and the owner
never marks it. `service.recurring_payees(db, user_id, as_of=None)` returns `RecurringPayee`s
(`cadence`, `typical_minor`, last charge, `next_expected_on`, the latest Head); its consumers are the
trends Recurring/Everyday/One-off split (#517) and suggested Bills (#519).

Rules (`recurring.py`, constants named there):

- **Charges** are the payee's posted Expenses and refunds up to `as_of`, in My share. Refunds are
  netted per payee: each reduces the latest earlier expense (floor 0, leftover dropped; a refund
  with no earlier expense is ignored); expenses netting to zero are not charges.
- **Similar amount:** within 25% of a reference amount or the ₹20 floor, whichever is larger. 25%
  absorbs usage-priced bills and small price changes; the floor stops a ₹30 cloud bill that swings a
  few rupees from failing on a percentage of almost nothing.
- **Monthly:** in the last 4 calendar months, **including the current one** (so a stopped
  subscription drops out), months with 1-2 charges give a month sum; 3 of them must be within
  the band around their median. A month with more than 2 charges disqualifies it, which keeps
  frequent payees (food delivery, cabs) out. Typical is the median of the three most recent in-band
  months, so a price change converges to the new price. Next expected is one month after the last charge.
- **Yearly:** the last two charges are 335-395 days apart at a similar amount and the latest is
  within 395 days of `as_of`; next expected is 12 months after the last charge.
- **Likely yearly:** a lone charge within 395 days whose wording (title, merchant, counterparty,
  note, Head name) says annual fee/plan/subscription/membership, membership, renewal or yearly
  plan/subscription. A suggestion only: `is_recurring` is False.
- Medians are integers (the floor of the mean of the middle two for an even count).
- **Excluded:** `needs_review` rows, soft-deleted rows, non-spending types and rows without a payee
  key. One-off rows are included; trends decide precedence. History loaded is 25 months.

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
- **24-month window, then incremental.** `BACKFILL_WINDOW` is 730 days. The first connect starts a
  broad backfill reaching `BROAD_QUERY_WINDOW` (183 days); when it is done (and for every existing
  connection whose window starts later than 24 months ago) a **one-time backward extension** runs:
  `backfill_extend_before` is set to the old window start, `backfill_window_start` moves to today − 730,
  and the state returns to `running`. While it is set the query is
  `build_extension_query(after, before)`: `[window_start, extend_before)` from the `banks_cards`
  senders only (no keywords, merchants or investments; trust still comes from DKIM). It is
  idempotent (stored ids are skipped; a duplicate leaves the record and its `parse_state` alone), uses
  the same per-pass caps and processor pre-triage, and clears `backfill_extend_before` when exhausted.
  Backfill passes never advance `history_id`/`history_synced_at`, so the next incremental pass covers
  everything that arrived meanwhile; the extension never runs twice. It costs a one-time batch of
  extra extraction model calls on the owner's own LLM provider. The broad backfill is:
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

### Paid for someone else (#542)

No new field or ledger: the rules ride the finance tool descriptions (`log_expense`,
`update_expense`, `list_transactions` and the `note` / `query` parameters), never the system
prompt. A row's `note` is the owner's **Comment**; it is where the Assistant finds out later who a
payment was for.

- Paid a merchant for someone who will pay it back → stays an Expense, `my_share` 0, the Comment
  says who ("for dad"). Spent no longer counts it.
- A gift → full My share, under the Gifts Head (the seeded default; a "Gift" Head would be a duplicate), never Family.
- Money sent to a relative → `family`, sent.
- A relative paying the owner back → `family` received (`flow` `in`), with a Comment naming who;
  Came in does not count it.
- "Who was this for?" / "what did I pay for dad?" → `finance.list_transactions` `query`, which
  matches title, merchant, counterparty and `note`.

The Money list reads My share on an Expense row (T2; AC6–AC8): My share 0 shows the total paid in
the muted tone, unsigned, with "Not yours" and the start of the Comment under the title (never
`−₹0`); 0 < My share < total shows `−₹<My share>` with "of ₹<total>" and the Comment; a full share
is unchanged and shows no Comment. The Pane's review card uses the same amount reading.

### Email pipeline: AI reads, code verifies (#354, ADR-0055 Addendum #5)

`capture/processor.py` consumes `source = gmail`, `parse_state = pending` records:

0. **Claim.** Each record is claimed with a conditional `UPDATE … SET parse_state = 'processing'
   WHERE parse_state = 'pending'` (rowcount checked), so two passes never read or book the same
   email; a failure releases it to `pending`, and a claim older than 30 minutes (a crashed pass)
   counts as a failed attempt and is released (or turns `failed` on the third).
1. **Pre-triage, no model call** (`triage.py`, pure; first rule wins): `untrusted_sender` (DKIM
   domain on no allowlist we use → `ignored`, kind `other`), `otp` (read on the **raw** body: an
   OTP / verification / secure code / PIN cue next to a 4–8 digit code, or OTP language once safety
   sentences — "never share / never ask / will never call / never give / beware / do not disclose"
   — are dropped), `statement` (a CAS registrar's mail with "Consolidated Account Statement" /
   "CAS" wording or a PDF attachment, or a bank statement notice in the **subject** — in the body
   only when no transaction verb is there, so "register for e-statements" footers never drop a real
   alert → kind `statement`, CAS mail reaches `processor.handle_statement`, the #359 hook),
   `promo_sender` (`mailers.` / `promomail.` / `offers.` / `marketing.` / `news.` / `digest.` /
   `updates.` … senders and `smartbuyoffers.co`, unless a transaction verb points at a figure; a
   **bank-signed** marketing subdomain whose body states any rupee figure always reaches the model)
   and `no_amount` (no money figure at all). Triaged records keep `parser_version = triage-v1` and a
   `Not read: …` note. 12 of the 43 synthetic corpus emails (28%) are settled here.
2. **Read** (`extraction.py`). The extraction-tier model (`settings.extraction_model`, through the
   `app.ai.llm` seam, `temperature=0`, **no tools**) reads one email into `EmailExtraction` (kind,
   amount and balance **as written**, debit/credit, last-4, institution, counterparty, merchant,
   date, reference, title, Head, ≤ 4 tags, type, place, confidence, an optional question with ≤ 3
   answers; receipts carry total, date, items, place). **What it sees is shrunk first**
   (`prepare_body`): quoted replies, `>` lines and boilerplate sentences (unsubscribe, disclaimers,
   "system generated", "never share", app/social/legal text) are dropped, then the body is capped at
   2,500 characters (4,000 for merchant receipts). **The prefix is byte-stable** for prompt caching:
   the system prompt and the `<owner-context>` block (the owner's Heads and payee rules, as data)
   are identical for every email; the per-email part follows, announcing a random tag and wrapping
   the email in `<email-TAG>…</email-TAG>`. Every value placed in a block has tag-like text
   (`<email>`, `< /email>`, `<email-…>`, `<owner-context …>`, attributes) and zero-width
   characters stripped. The schema is lenient where harmless and keeps amounts as strings.
3. **Verify** (`verify.assess`, pure) — over **exactly the text the model saw** (`model_view`):
   - kind first: otp / statement / failed_or_declined / other → `ignore`; a promo → `ignore` unless
     it says money moved (then it can only stage); a receipt → `receipt` (never booked, #356).
   - **body guard**: OTP language → `ignore`; declined / failed / reversed / not been processed /
     unsuccessful → stages `failure_language`, whatever the model says.
   - **amount proven** (`amounts.amount_in_body`): strict Indian (`1,23,456.78`) or Western
     (`123,456.78`) grouping (`12,345,67`, `5,00` are not amounts), integer paise, and the body
     states that rupee value as a money figure (next to Rs/INR/₹ or `INR`/`/-` after, or grouped /
     with paise). Bare integers, numbers followed by `%`/`x`/`points`, and foreign-currency figures
     (`USD 500.00`) are never rupee figures.
   - **amount anchored** (`amounts.anchor`): each transaction verb (debited, spent, paid, sent,
     withdrawn, charged, credited, received, deposited, refunded, "payment of", "txn / transaction /
     credit / debit / deposit / SIP / payment … of", and "for" only right before Rs/INR/₹) and each
     **amount label** (Amount, Amt, Txn/Transaction Amount, "(INR):", "Rs.:" cells) anchors its
     **nearest** figure. With more than one distinct rupee figure in the body, the amount must be
     anchored (else `amount_unanchored`) **and every other figure must be explained** by a balance /
     available / limit / credit limit / outstanding / due word (else `amount_ambiguous`) — so a verb
     planted in a remark cell next to a second figure never decides the amount. Zero figures ("Total
     amount due is now Rs.0.00") never count. A balance counts only when a balance word points at
     it. Investment confirmations are exempt (they never book alone).
   - **sender proven**: `dkim_domain` on `BANK_DKIM_DOMAINS` (domain or subdomain; not From
     alignment — HSBC signs as `hsbc.com`); platforms only for `investment_confirmation`.
   - **identity proven**: last-4 only in a masked/ending context (`XX1234`, `**1234`, `ending 1234`,
     `A/c 1234`, `a/c no. 1234`, `Account Number: XX1234`, `card no 1234`, `SuperCard 0618`) and not
     part of a longer number; unmasked digits only right after an account word and only as exactly
     four. When the model gave none, code reads the owner's own account itself (`own_last4`: "from
     account 9556", "your A/c **9556"; exactly one such account named, never a payee's "to A/c …";
     on a credit only the account money went "to"/"in", never the payer's "from account 5678").
     A reference needs ≥ 8 digits on a token boundary, not masked and not an account number.
   - **whose account** (`account_owned`, `verify.owns_last4`): on a bank-signed alert the digits
     are the owner's own when the bank says so — `own_last4` reads exactly them ("debited from
     your A/c XX9556", on a credit "credited to your account XX1234"), or, on a card's own alert
     with no other own account named, "your … Card ending 9649" ("received towards your HDFC Bank
     Credit Card ending 2210") or, on its charge alert, the card in its masked context ("Card no.
     XX8003"); a toll's tag is the issuer's charge to its holder. Never an add-on / secondary /
     supplementary card, never digits that are only the other leg's ("sent to A/c XX4321",
     "from A/c XX9556 to A/c XX4321" when the model named 4321).
   - **which kind of account**: a card alert is on a credit card; a bank or UPI alert is on a
     bank account **unless the bank says the money moved on the owner's credit card**
     (`verify.own_card_last4`): a UPI payment made with a RuPay credit card ("debited from
     your HDFC Bank RuPay Credit Card XX1308", a refund "credited to your … Credit Card
     XX1308") is on the card ••1308, its digits read by code when the model gave none, and
     "your … Credit Card" proves it is the owner's. Never a card that is only the other leg
     ("debited from your A/c XX9556 to HDFC Bank Credit Card XX1308", a bill payment), so
     one card's UPI spends and card alerts share one account and never discover a bank
     account with the card's digits (tracker #4). Before this, they did (production: HDFC Bank
     ••1308, 280 UPI spends, never a balance, beside the card ••1308). Migration
     `2026_12_04_finance_upi_card_rows` moved such a bank account's rows and candidates to
     the owner's live card at the same bank with the same last-4 and archived it — only when
     it never had a balance, every row on it is a captured Gmail expense from a UPI alert
     that the owner never edited, and no transfer leg, bill, card statement or loan report
     names it.
   - **FASTag tolls** (`fastag.read`): toll wording **by the amount** (toll plaza / `TollPlaza` /
     toll transaction; a bare plaza / parking only in FASTag mail; never "toll plazas" marketing)
     **and** an Indian registration number (`TG08BG5569`: a 1–3 letter series, spaces allowed; no
     series only right after a vehicle cue, so a PIN code "MH 400013" is not a car) or a numbered
     tag id, on a bank-signed **debit** the model did not call a transfer / refund / income.
     Recharge / top-up / load / credited / reversal / refund wording is never a toll (a FASTag
     recharge is money moved into the tag) — except in the holder's advice ("If you wish to
     recharge your FASTag, click here", "To recharge your FASTag using UPI …"), which says nothing
     about this transaction and is ignored here and by the recharge reader. The tag is the account: kind `wallet`, named "ICICI
     FASTag TG08BG5569" and matched by the full vehicle number (two cars ending alike are two
     tags), last-4 = the vehicle's last four digits (a bank-linked tag whose alert names the bank
     account keeps that account). The plaza is read after "at" (or the model's merchant when the
     text states it); the dedupe key is the toll's transaction id (≥ 8 digits), else vehicle +
     date + the time in the toll's own sentence (or the model's time when the body states it;
     never a footer's "Call us 09:00"), prefixed `toll:`. **Subject cue** (`fastag.read_cued`):
     an issuer alert that names no vehicle or puts the plaza far from the amount (ICICI's "ICICI
     Bank FASTag transaction alert") is a toll too when the **subject** says FASTag, the model
     read a proven-amount debit as spending (`expense`) at a toll-plaza merchant, and the body
     names that plaza (its name or toll wording); every exclusion above still holds (recharge /
     top-up / load / credited / reversal / refund wording, a model transfer / refund / income).
     With no vehicle the tag is the issuer's: the wallet "ICICI FASTag" (no last-4), else the
     owner's only wallet from that issuer; the key falls back to `toll:tag:<date>T<time>`.
   - **FASTag recharges** (`fastag.read_recharge`): the issuer's own "your FASTag TG08BG5569 has
     been recharged with Rs.1,000.00" alert (a bank sender, no bank-account digits, no debit
     wording, FASTag + recharge / top-up / load wording in the subject or body, never a failed /
     reversed / refunded one, the model not calling it spending) is a **credit on the tag's
     wallet** typed `transfer`: the tag's side of the bank or card debit that paid for it, which
     own-money pairing folds into that debit's row. "recharged / topped up / loaded with ₹X"
     anchors the amount without saying which way it went.
   - **direction from the verb**: the **nearest** debit/credit verb anchoring the amount decides
     and wins over the model; a disagreement with the model's direction or type stages
     `type_conflict`; no direction at all stages `type_unclear`. **Money coming in** (income,
     refund) may book only when a credit verb **outside** the model-reported merchant /
     counterparty and any remark / narration / info cell points at the amount (`credit_proven`);
     otherwise `type_unclear`. A debit with no verb keeps the model's direction (an outflow cannot
     inflate income).

   - **confidence**: a debit verb proves the direction, not the type (a bank or UPI debit may be
     a transfer, a card bill or an EMI), so the model's confidence < 0.75 stages `low_confidence`
     — except when the model called the row **spending** and the evidence is a spend by nature:
     a charge on the card itself (a card alert on the card account with a debit verb, including
     the issuer's "Thank you for using your … Card ending 2210 for Rs.…" charge sentence; a bare
     "Thank you for using your card" footer proves nothing, and "A refund of … processed to your
     card" is money in) or a toll. That posts with the model's Head, or none if it named none.

   An unproven amount or sender → `evidence`: no row at all. Otherwise the reasons collected —
   also low confidence on a type and no account — make it `book` (none) or `stage`.
4. **Resolve** (`accounts.py`). The account by institution (from the DKIM domain; names compared
   on a normalised key, so "HDFC" matches "HDFC Bank") + last-4 + kind: an existing one, else a
   `discovered` account ("HDFC Bank", "HDFC Bank Credit Card"; `last4` stored separately). An
   archived account is never re-created (the row stages without one). **When the alert proves the
   account is the owner's** (`account_owned`) **code confirms it** (`accounts.confirm_owned`,
   the same path as "Yes, mine": every row that waited only on it posts) — unless another of the
   owner's accounts has those digits as a different kind or bank (`accounts.conflicts`; a
   wallet's vehicle digits are never compared), which still asks. A proven balance updates a
   **confirmed** bank account the body names (its last-4, or a masked tail such as ICICI's
   "Account XX947", see below), as of the time the email states (its date and time, owner-local),
   unless a newer balance is stored; a discovered account takes no balance, and neither does an
   account found only because it is the sender's one account (a body with no digits: the balance
   could be a FASTag's or another account's). **A row on a
   discovered account waits** (`new_account`): it asks "Is HDFC Bank ••2210 yours?" ("Is ICICI
   FASTag ••5569 yours?" for a wallet; one question per account — every waiting row carries the
   same text) with one answer, "Yes, mine" (`account_answer: mine`). There is no per-row "Not
   mine": an account that is not the owner's is archived from Money settings (see Accounts
   above). **The account question is asked first**: answering it, or confirming the account in
   settings, confirms the account and posts every row that waited only for it; a row that also
   waits on something else (a possible repeat, its type) then asks that question instead.
   Answering a row staged for another reason never confirms the account. `account_answer` is a
   400 unless the row still asks that question about a discovered account (`not_mine` is a 422).
   A FASTag toll (no payee rule) books as
   "Toll at Dukkavanipalem toll plaza" (CamelCase and shouting prettified), Head **Travel** (the
   owner's, never created), tags `car`, `toll`, the plaza as its place (the plaza table maps it to a
   city). The payee rule
   (`find_payee_rule`, counterparty then merchant) wins over the model for Head, type, tags and
   title; Head names map onto existing Heads only. **Questions are deterministic and short, one per
   row, by its first reason — never the model's text** (`pipeline.review_prompt`, amounts formatted
   by code): `new_account` "Is <Institution> ••<last4> yours?"; `type_unclear` / `type_conflict` /
   `low_confidence` "₹X to <Payee> — spending or money moved?" (Spending / Moved to my account /
   Investment; a credit: "₹X from <Payee> — income or money moved?", Income / Moved from my account
   / Refund); `possible_duplicate` "₹X to <Payee> again on 12 Nov — a separate payment?" followed by a
   "This one:" line and an "Earlier:" line, each listing every known field (amount, payee, date,
   account, source, reference, Head, title, note; unknown ones left out; capped at 500 characters,
   notes shortened first), built by code on every path that asks it (capture, requeue, hygiene)
   (Yes,
   separate / No, same one: `duplicate_answer: same` removes the row, restorable; a 400 on a row
   not asking it, and when the payment it would repeat is gone — the last copy is never removed);
   `amount_unanchored` / `amount_ambiguous` "Check the amount: ₹X to <Payee>?"; `no_account`
   "Which account paid ₹X to <Payee>?" offering up to three of the owner's confirmed accounts
   (the sender bank's own only, matched exactly, when it has any of that kind; `account_id`; a row
   that also waits on something else then asks that instead of posting), or
   "Is ₹X to <Payee> yours?" when they have none; `card_unknown` and
   `self_transfer_unpaired` keep #355's wording. The model's answers may fill a free slot on a type
   question; they are dropped when they leave the allowlist, set an id, name an unknown Head or
   contradict the proven flow (an "income" answer on a proven debit).
   When the body shows no usable last-4, a bank-verified sender pins the account only if the
   owner has exactly one confirmed, live account of the alert's kind whose institution equals
   the sender's (`accounts.sole_account`, applied in `processor.resolve`, so ingestion and the
   requeue agree); `no_account` is then dropped and nothing is asked. The institution must match
   exactly ("SBI" is not "SBI Card"), an account with no institution never counts, and an
   unconfirmed (discovered) account of that kind at the same bank makes it ambiguous. A masked
   three-digit tail in the body ("from your Account XX947": an account word, at least two mask
   characters, exactly three digits, one distinct tail; `verify.account_tail`, kept on the
   assessment, never a last-4) narrows those accounts first to the ones whose last-4 ends with
   it; none ending with it means a different, unknown account, so the question stays, and the
   "Which account?" options list the ones ending with it first. Never used
   for card issuers and lenders (`trust.NON_BANK_INSTITUTIONS`), or for a bank alert about a
   credit-card bill. Zero or several matches keep the question.
   **A debit card is its bank account** (#566): when the alert's own wording says the money moved
   on a debit card ("Debit Card ending 2314", "debited via Debit Card **2314";
   `verify.debit_card_last4`: it reads only the sentence that carries the transaction, never a
   footer ("Block your debit card 5678", a promo; a footer phrase is cut from its marker to the
   end of its sentence, and so is a "limit" phrase; `;` also ends a sentence, so "debited via Debit Card XX2314 at SWIGGY on 14-11-26; daily limit Rs 50,000" keeps its transaction part; sentences never split
   after "No.", "Rs.", "A/c no."), only a masked or "ending" form, and never when the
   transaction text says *credit card* ("Debit Card payment of Rs 500 using Debit Card XX2314" is
   a debit card), whatever the mail kind
   the assessment is kind `bank`, and the card's digits are not an account's last-4. The digit-less
   resolution above then applies: the owner's one confirmed, live **bank** account at that
   bank (investment accounts are another kind and never count), else the "Which account?"
   question with those accounts as options. No credit-card account is ever created or reused
   from a debit card's digits, and a debit card's digits are never taken as a bank account's
   last-4 either ("debited from your account via your Debit Card XX2314" resolves to the bank's
   confirmed account or asks "Which account?", never a bank ••2314).
   **Cash is Spent** (#566): a debit on a bank account whose payee or alert says cash left at an
   ATM ("ATM withdrawal", "CASH WDL", "NFS*CASH WDL*43", "cash withdrawal", "withdrawn at/from ATM", "cash withdrawn", and "at ATM" in a debit transaction sentence; matched only in the
   payee / merchant / title or the mail's transaction sentence, `hygiene.says_cash_withdrawal`,
   never a footer like "daily cash withdrawal limit" and never a deposit) is an `expense`
   (`own_money.classify` rule `cash_withdrawal`, placed after the loan, own-account, wallet,
   card-bill, investment and own-name rules, which prove more)
   on the day it is withdrawn and never asks "spending or money moved?" (not at booking, not in
   the hygiene backfill). The owner's payee rule still wins; no Head is added. Masks such as `1234XXXX9947`,
   `XXXXXXXX9947`, `A/c no. XX9947` and "Account XX9947 has been debited" read as last-4; a
   three-digit tail (`XX947`) never does.
5. **Book** (`pipeline.book_parsed`). Dedupe by reference id **with the same amount**, then
   account + amount + day + payee **by flow** (outflow = expense/transfer/investment, inflow =
   income/refund, so a retyped row still dedupes the bank's second alert) — strong merges as
   evidence, medium stages as a possible duplicate. **The evidence can prove two
   transactions** (#566): on a `bank` account, two alerts from the same sender and the same
   template (same mail kind, same subject once digits and amounts are dropped) that each state a
   verified available / after balance and differ are two transactions, even with the same amount,
   day and payee. The rule lives inside `_find_match` (`pipeline._without_separate_evidence`,
   `evidence_proves_separate`), reading the incoming alert's stored balance and template through
   its source record (`apply_extraction` writes the reading before booking and restores the
   earlier one if booking raises), so every caller gets it: booking, `accept_candidate`, the duplicate lookup,
   "No, same one" (`duplicate_answer: same` on such a pair drops `possible_duplicate` from the reasons and, when none remains, books the row as its own, else keeps it staged and asks its next reason's question (the row's question and options move on, as for every resolved reason), instead of
   removing it) and the requeue. Two different templates (a card's "balance on your card" against
   an account alert's, rounded against exact) keep today's matching, as does a side with no stated
   balance; a reference-id match is unaffected. **A toll dedupes by its own key only**
   (`toll:<txn id>` or `toll:<vehicle>:<date>T<time>`): a return trip paying the same plaza the same
   amount the same day is two tolls, never a possible duplicate; the same alert twice merges. A
   toll with no key (`toll:rec:<record>`) is only ever a *possible* repeat of the same tag, plaza,
   amount and day — asked, never merged.
   **Auto-book gate:** amount proven and anchored AND sender proven AND a confirmed account AND (a
   proven spend, or confidence ≥ 0.75) AND a type that agrees with the verb AND no failure language
   AND not a possible duplicate AND a money-moving kind → `posted`;
   otherwise `needs_review` with a question, and the candidate stores every open reason in
   `review_reasons`. **Investments** (`investments.py`): a confirmation pairs with a captured bank
   debit of the same amount within ±3 days that reads as investing (typed investment, or paid to
   the platform / a clearing house; whole-word match, a platform name of ≥ 3 characters) and that
   no other confirmation has claimed; pairing retypes it `investment`, sets the platform as
   counterparty and attaches the evidence, and posts a waiting debit only when its open reasons are
   all type-only (`type_unclear`, `type_conflict`, `low_confidence`). Unpaired, it stages and the
   later debit completes it on the same terms (owner-local dates throughout).
   **Own money** (`own_money.py`, #355) runs on every other proven alert before it books,
   unless the owner's payee rule sets a type; first rule wins: (1) the payee/narration shows
   another own account's last-4 in a masked context → `transfer` with `counter_account_id`
   — unless that account is `investment` kind: then a debit is `investment` and a credit a
   redemption (`income` tagged `redemption`), counterparty `pipeline.account_label` ("HDFC Bank
   ••4522"), `counter_account_id` still set, so it never pairs as a move (tracker #3);
   (2) a **wallet load**: a bank or card debit whose payee recharges a FASTag ("FASTAG
   RECHARGE PAYTM", "ICICI FASTag Top-up") or loads a prepaid wallet ("PAYTM WALLET ADD
   MONEY"; a bare "recharge" is a phone bill), while the owner has a live `wallet` of that
   sort → `transfer` into it, counter = the tag its vehicle / issuer names, else their only
   tag (several and no clue: no counter). The money is spent when the wallet spends it (a
   toll), so the load must not count as well; with no live wallet (none yet, or "Not mine")
   the wallet's spends are never seen and the load stays spending. The body speaks only when
   no payee was read; failed / reversed / refunded loads never match; (3) a **bank** debit to CRED, to a card issuer with credit-card wording ("ICICI BANK
   CREDIT CARD", "CC PAYMENT", "SuperCard"; never "debit card"), or to an issuer's card desk
   through a biller ("BILLDESK*HDFCCARDS", "SBICARD PAYMENT") → `transfer`, counter = that
   card when exactly one is known; an issuer with no card of the owner's stages `card_unknown`
   ("Paying your <issuer> card? ₹X": Yes, my card / No, a payment); (4) a credit on a card with
   "payment … received" wording and no refund/reversal → `transfer` (the card leg of a bill);
   (5) a payee on `investments.INVESTMENT_PLATFORMS` (Zerodha/Coin, Groww, Vested, INDmoney,
   CoinDCX, Upstox, Kuvera, Paytm Money, Angel One, Dhan, ICCL, NSE Clearing, BSE StAR MF, CAMS,
   KFintech, PPF, NPS, fixed deposits, "SIP" beside a mandate/fund word, "MF" beside a
   NACH/ACH/mandate word: "NACH HDFC MF") → a debit is
   `investment` with the platform as counterparty; a credit from one is a **redemption**:
   `income` tagged `redemption` (Came in, never Spent; still needs `credit_proven`); (6) the
   owner's own name (`User.name`: full name in any order or run together, first name + an
   initial of another name, or the first name alone among rail words; "Aasish Kumar" is not
   "Aasish Rampalli") → `transfer` when the alert names another own account (invested, as in
   (1), when it is an `investment` account), else it stages
   `self_transfer_unpaired` ("₹X to … — moved to your own account?": Yes, my account / No, a
   payment); (7) **moved wording** (`hygiene.says_moved`: "Transfer to payee Car", "Card
   payment to …") on a debit no rule above placed: the row stays an expense but stages
   `type_unclear` ("spending or money moved?"), so it counts nowhere until answered. A rule replaces the model's type doubts (`low_confidence`, `type_unclear`,
   `type_conflict`) like a payee rule does; the money checks stay. The model's type stands
   when no rule fires. **Pairing**: a `transfer` debit on one own account and a `transfer`
   credit of the same amount on another within 3 days (from the stored assessment's direction),
   neither `user_edited`, no counter account pointing elsewhere, both legs' open reasons only
   type/own/new-account ones → ONE row: the debit row is kept with `counter_account_id`, the
   credit's candidates move onto it (merged) and the credit row is soft-deleted; the type and
   own questions are answered (a waiting debit posts), an unconfirmed account still asks.
   Either leg may arrive first; a repeat credit alert from the same account folds into the
   same row. **Backfill**: rows booked before #355 get the rules and pairing once per owner at
   the end of the next extraction pass (marker: a `finance_import_cursors` row, source
   `flow-backfill`, watermark `own-money-v2`; v2 added wallet loads, so an owner on
   `own-money-v1` runs once more; a failure rolls back and retries next pass);
   `user_edited` rows and rows whose type question the owner answered are never touched.
   **Requeue** (`requeue.py`, once per owner at the end of the next pass; marker source
   `capture-requeue`, watermark `requeue-v6`; an owner already on `requeue-v1` runs v2 once,
   `requeue-v3` runs the same pass again for tolls the footer advice had ruled out, and
   `requeue-v4` runs it again after the review-queue audit — card tag, owner surname, payee
   history, shop-QR debits, differing references, a card bill already answered for its payee, and `requeue-v5` once every plain debit is
   spending, so rows waiting on "spending, family or money moved?" for a debit post as expense,
   and `requeue-v6` once an Amazon Pay payment and a charge at another named payee stop asking):
   first every discovered, unarchived account that a stored alert on its rows proves is the
   owner's (`account_owned`, today's verification, no model call) is confirmed through the "Yes,
   mine" path (one savepoint per account: rows waiting only on it post, the rest ask their next
   question). Then every waiting `gmail` row (not `user_edited`) whose
   open reasons are only `no_account` / `low_confidence` / `possible_duplicate` / `new_account` /
   `type_unclear` / `type_conflict` / `card_unknown` is re-verified from its stored extraction and body (no model
   call) and re-resolved **in place**: a FASTag gets its wallet account, Head, tags, title and plaza;
   a proven spend drops `low_confidence`; the owner's own account digits are read by code; the
   own-money rules run as on a fresh booking and a transfer leg then pairs with its other leg. The
   row's type stands (a rule's, or the one an earlier pass gave it) and keeps every doubt the
   evidence raises about it (`own_money.retyped`), except that a type code decided where the model
   doubted (payee history, a shop-QR debit) becomes the row's type (an `expense` with no Head takes
   the resolved Head); a row the owner's payee rule would type differently is left alone. A
   `card_unknown` row posts as a transfer when the owner already answered "Yes, my card" for the
   same payee or the card now exists; one whose own-money rule no longer fires is left alone. A
   `type_unclear` row tagged `loan`/`transfer` keeps that doubt (hygiene's rule; a `credit-card` tag
   alone no longer raises it, so those purchases post). It is re-matched with its new key and nothing is merged or created:
   only a row whose match is not itself waiting on "a separate payment?" asks it, so of two rows
   that match each other only one ever does. With nothing open it posts; otherwise it asks the
   first open question (the account, then a possible repeat, then the rest). Every other waiting
   row keeps its state and gets the short deterministic question. Each row runs in its own
   savepoint: one it leaves alone leaves nothing behind (not even a discovered account), and a row
   that fails is logged and skipped; a re-run that reaches the same verdict changes nothing. Then
   every `gmail` row (posted or waiting, not `user_edited`) whose stored evidence today reads as a
   toll (including the subject cue) gets the tag's wallet, Head Travel (the owner's own, no payee
   rule), tags `car`, `toll`, "Toll at <plaza>" and the plaza (only when it has no place yet) — a
   posted row keeps its amount and status; a waiting one drops `no_account` and asks its next
   question or posts. Last, the retired "Not mine" answer is dropped from stored options.
   **Related repeats** (`pipeline._find_related_repeat`, after the exact matcher finds nothing;
   always a *medium* match, so the existing `possible_duplicate` question asks, never a merge, and
   `duplicate_answer: same` answers it): (a) a **toll** the tag's wallet and another account both
   report: the same amount within `pipeline.PAIR_WINDOW_DAYS` (one day either side: the FASTag
   alert and the UPI debit can straddle midnight) where one side is a FASTag toll (wallet account, tag
   `toll`) and the other, on a different account, names a toll / plaza / FASTag / NHAI (the UPI
   or card side), either arriving first; (b) a **card bill** reported twice: the same amount
   within the same `PAIR_WINDOW_DAYS` where both payees read as a card bill (`hygiene.reads_card_bill`: CRED, "bank
   credit card", "card payment/bill/dues", SuperCard) or the older row is tagged `credit-card`,
   on any account (the CRED payment and the bank's own alert). A return trip through one plaza on
   the tag itself is still two tolls, even a day later (only a FASTag row against a non-FASTag row
   pairs; a toll dedupes by its own key on the same wallet), and the same amount two days apart
   is two payments.
   **Money-hygiene backfill** (`own_money.hygiene_once`, once per owner after the own-money
   backfill, before the requeue; marker source `money-hygiene`, watermark
   `money-hygiene-v1`; a failure rolls back and retries): rows already **posted** from Gmail,
   not `user_edited`, not already asking or answered (a row keeping a question other than its
   account's is skipped), that (i) repeat an *older* row by the related-repeat rules (the newer of
   the pair asks, so one answer settles it: `possible_duplicate`), or (ii) are typed `expense`
   and are tagged `credit-card` / `loan` / `transfer`, read as moved wording, or a rule above
   would call a transfer (`type_unclear`) are turned into Money questions. **They are never
   retyped, re-valued or deleted**: the row goes `needs_review` with the deterministic question
   and its candidate stages the reason; an owner payee rule that sets a type is respected. The
   bell mirrors them under its cap (`MAX_MONEY_ITEMS`, "N more on Money"); re-running raises
   nothing new. Tests: `tests/domains/test_finance_money_hygiene.py`.
   **Family**: a payee rule of type `family` wins over every own-money rule (so a family member
   is never a self-transfer; a relative who only shares the owner's surname never matches the
   self-name rule anyway). The leg is booked at its plain type first (debit → expense, credit →
   income), so the candidate and duplicate matching keep the proven side, then retyped `family`
   with that `flow`; a refund or investment alert stays what it is. When the retyped row still waits on a type reason, it asks a family question instead of the plain type's (`own_money.family_question` + `person_payee_review_options(side, current=family)`), so every answer keeps it family; an alert with no proven side is booked as sent and asks which way it went. Duplicate matching treats a
   family row as being on its `flow`'s side. The backfill never reads a family row, and a review
   accept without a type keeps a family row family.

   **One-off proposal** (`capture/one_off.py`, pure; #515). When capture creates an Expense it sets
   One-off if the title, merchant, counterparty or a tag reads a one-time kind (income / advance /
   self-assessment tax, jewellery, tuition, a college / school / university / semester / admission
   fee, a down payment), or the amount is at least 3x the median of the Head's net My share over its
   last 6 complete calendar months and at least ₹5,000. The history counts only live posted rows that
   are not already One-off (past outliers never inflate the baseline), needs 3 months with spend,
   and does not exist without a Head. The model's `one_off` hint decides only when that threshold
   cannot judge (no Head or thin history); a normal-sized amount stays regular whatever the model
   says. Expenses only (never a refund, transfer or investment), auto-posted or waiting for review.
   It is set once, at creation: re-reads, the requeue, merges and accepting a candidate never write
   `one_off`, so the owner's flip stands.

   **Cashback recognition** (`capture/cashback.py`, pure; #527). A credit on a card (the proven
   direction is credit and the account kind is a credit card, or the alert is a `card_alert`) that
   the model typed `refund` or `income` books as a `refund` with `cashback` set when
   `says_cashback(body)` proves it: one sentence ties *cashback*, a reward-points redemption or an
   annual / joining / membership / renewal fee reversal (reversed, refunded, or waived and credited)
   to the credit itself. Offers and promo footers ("get 5% cashback", "earn up to 10%", "cashback
   offer", anything with a `%`) and safety-boilerplate sentences never qualify, so a plain merchant
   refund with a promo line stays a refund. `_create_from_candidate` writes `cashback` and leaves
   `head_id` empty, whatever Head the model or a rule suggested; the row's `account_id` is the card
   the capture resolved. An owner's payee rule with a type wins; a payment received on the card is
   still a transfer (the refund wording test blocks it). A debit never qualifies ("cashback coming"
   stays an Expense). The Gmail query also searches `cashback`, `reward`, `"annual fee"`,
   `membership`, `renewal` and `subscription`.

   **Cashback backfill** (`own_money.cashback_once`, once per owner after the money-hygiene
   backfill; marker source `cashback-backfill`, watermark `cashback-v1`; never raises). Scans Gmail
   `refund` rows that are live, not `cashback`, not `user_edited`; re-reads the stored evidence
   (proven credit on a card + `says_cashback`) and sets **only** `cashback` on a match. Tests:
   `tests/domains/test_finance_cashback.py`.
   **Debit-card repair** (`debit_card_repair.run_once`, after the extraction pass in
   `processor.run_after_sync`, once per owner; marker source `debit-card-repair`, watermark
   `debit-card-repair-v1`; never raises; each row in its own savepoint, an amount never changes,
   a failure is logged and skipped). (1) A live credit card whose every captured alert says
   "Debit Card" (today's `verify.assess` over its stored reading and body) moves its captured,
   un-edited rows to the bank account the resolution above picks, each **together with its
   candidates** (a candidate never moves without its row), then is archived; with none or several
   such accounts, or when a transfer leg or a bill still uses the card, it is left alone. An
   owner-edited row stays on the card with its candidates: the rest move, the card is not
   archived and the card counts as not done (the marker retries, then caps). Before a row moves
   the matcher (`pipeline._find_match`, the row excluded, evidence included) looks at the bank
   account: a strong match (the bank's own alert of the same withdrawal) merges (the row is
   soft-deleted, its candidate `merged` into the existing row, as `book_parsed` merges); a
   medium match moves the row and stages it as `possible_duplicate`. (2) A candidate `merged` into a row on a `bank` account is re-booked as its own row,
   made from the candidate's fields as `book_parsed` makes one (the 6 Mar case), when the mail
   evidence proves two transactions (same sender and template, both verified balances, differing).
   The owner's past answers are not the source of truth: a merge the owner accepted is treated
   like an automatic one. The same payment reference is never re-booked. The re-booked row keeps the original's open reasons (minus the repeat question): it posts only when none is left, else it is staged on that question. (3) A waiting bank row whose only open doubts are about its type and whose alert says cash
   left at an ATM posts as an expense and its candidate leaves staged. The marker is set only when no item is
   left not done (a failure, or a card whose bank account is ambiguous or only discovered, or that
   keeps an owner-edited row; an unknown watermark counts as zero runs); else
   the pass runs again next time, up to `MAX_RUNS` (5) runs, then it logs and stops. The pass
   never moves a balance: the fake card's `balance_minor` stays, and the bank account's comes from
   its bank's own notices. Tests: `tests/domains/test_finance_debit_card.py`.
6. **Persist** on the record: `parse_state`, `kind`, a header `summary` (institution, kind, proven
   amount and the merchant as the model read it — never the counterparty, which may be a person),
   `parse_note`, `extraction_model`, `parser_version` (`email-extract-v2`) and
   `extraction_encrypted` (extraction + assessment JSON, Fernet). An `ai_audit_logs` row records
   kind, action, outcome, reasons and flags (no body, no names). Model parse failures are logged
   by error type and field paths only (`app.ai.llm.describe_parse_error`), never the output.

**The pass.** Newest first, at most `PASS_LIMIT = 150` **model reads** (triaged emails are free;
at most 10× that many records are settled) or `PASS_SECONDS = 240` of wall time (checked between
batches), with up to `CONCURRENCY = 4` model calls in flight
(`asyncio.Semaphore`). Each batch is claimed and committed **before** any model call; telemetry is
buffered through a sink and written afterwards; writes stay serial with one commit per email. A
failure costs that record only (`parse_attempts`, retried next pass, `failed` after 3). It runs right
after each Gmail sync for that owner and as its own job `finance_email_extract` every 5 minutes
(`max_instances=1`). `GET /gmail/connection` reports `extraction: {pending, processed}`.

**Staging is inline.** Every staged candidate with an amount owns a `needs_review` ledger row; it
counts nowhere until answered (PATCH with an option's patch + `status: "posted"`).
`POST /review/{id}/accept` posts that row, applies its overrides to a row already answered inline,
or merges it into a now-strong match; a row the owner removed is not found (the candidate stays
staged). `/ignore` soft-deletes a waiting row.

**Reparse and fixtures (owner-run, in the app container).** `capture/tools.py` prints aggregates
only, never a body, name or account number:

```
python -m app.domains.finance.capture.tools reparse --user-email you@example.com --dry-run [--limit 200]
python -m app.domains.finance.capture.tools reparse --user-email you@example.com [--limit 200]
python -m app.domains.finance.capture.tools export-fixtures --user-email you@example.com \
    --out /data/finance-fixtures.json --limit 200
```

(On the VM, prefix each with `docker exec -it jarvis-jarvis-1`.) `reparse` runs triage first:
`triaged_out` (by reason) cost no model call and `llm_calls` is the number that would; the rest is
re-read and verified. `--dry-run` writes nothing and reports counts by kind, actions, reasons
(including `amount_unanchored`, `amount_ambiguous` and `new_account`), would-post / would-stage,
proven vs unproven amounts, trusted vs untrusted senders, and bank-looking From addresses with no
DKIM domain or a non-bank one. Without `--dry-run` it refreshes stored readings; a record that never
booked books now if it passes, one with a candidate is never booked again. `export-fixtures`
writes anonymised JSON (`anonymize.Anonymizer`): account/card/Aadhaar numbers (also spaced or
dashed), the owner's name, greeting names (replaced everywhere), payees without a merchant, phones
(also spaced/dashed), VPAs, personal emails, PANs (any case), labelled ids (customer ID, CRN, IMPS,
UTR/RRN, order, invoice) and every remaining run of ≥ 6 digits become consistent fakes; amounts,
dates, merchants, bank addresses and 1800/1860 helplines stay. The file is **refused** if the
owner's name, email or any of their account last-4s survive (`anonymize.leaks`). Copy it out of
`/data`, review it, and add it to the test corpus.

### Bank balance notices (`capture/balance_notice.py`)

A bank account's balance is the last one a bank stated. A transaction alert that prints an
available balance sets it (`accounts.update_balance`, from the alert's own time), but HDFC's UPI
alerts print none, so the balance comes from HDFC's **daily balance notice** ("The available
balance in your account ending XX9556 is Rs. INR 1,06,621.62 as of 03-DEC-26."; 2025 mail says
"was", or "As of yesterday, 03-SEP-25 available balance is INR … in your A/c XX9556"). Before
this reader the model called that mail `other` and dropped it, so Money in bank (and Available)
stayed at a balance months old.

- **Code reads it, never the model.** Triage (`triage.BALANCE_NOTICE`, before the statement rule)
  settles a bank-signed mail with no transaction verb whose body states exactly one
  last-four / balance / date (`balance_notice.read`): `kind = balance_notice`, note "Not read:
  balance notice.", no model call, never a row. A balance followed by `Dr` is not read.
- **What it moves.** Only the owner's **confirmed, live bank account** with those last four at the
  signing bank (`accounts.find_account`): never a discovered, archived or other-kind account, and
  it never creates or confirms one. The balance is as of the **end of the stated owner-local day**
  and a newer stated balance is never overwritten. A notice dated after the day the mail arrived,
  or more than seven days before it, is ignored.
- **Salary (#558).** When a notice moves an account, the rise no booked row explains — new balance
  − (the previous balance notice + net posted movements on the account dated after it through this
  notice's day; a transfer counts in its evidence's direction) — is the salary when it is at least
  ₹20,000 and the notice's day is within 5 days of payday (either side, across month ends):
  `salary.record(..., stated=False)`, which applies the precedence rule (see "Salary"). The previous
  balance is the account's previous stored notice (dated before this one, at most a week older),
  never its current balance; whichever notice of a pair is applied second measures the pair (it
  looks both ways), so processing order does not matter.
- **Backfill.** Bank mail already settled as `ignored` / `other` is re-read once per owner after
  an extraction pass (`backfill_once`, marker `finance_import_cursors` source `balance-notices`,
  watermark `v2`): each notice found is re-labelled `balance_notice` and the newest sets the balance.
  `v2` also re-reads the notices `v1` already labelled, so the salary is learned from past paydays.

### Payee history answers small doubts (`capture/history.py`)

The owner should not have to teach a rule for a payee they have already booked many times the same
way. In `processor.resolve`, when no owner payee rule applies, the payee's **posted, undeleted** rows
(same `payee_match_key` on counterparty or merchant) act like a rule:

- **Type and Head.** Only when the open doubts are `low_confidence` and/or `type_unclear` (and
  optionally `no_account`). Needs at least `MIN_HISTORY_ROWS = 3` posted rows, at least
  `AGREEMENT = 0.8` of them on one type (`expense` or `income` only), and at least 80% of those on
  one still-active Head. Then the row books with that type and Head and the two doubts drop.
- **Account.** When the only doubt left is `no_account`: at least 3 rows of the same type, at least
  80% paid from one account that is active, confirmed (not `discovered`) and of the alert's kind and
  institution. The row is attributed to it. Never for a FASTag toll.
- **What history never does.** It never beats an owner rule. It never answers `type_conflict`,
  never types a refund reading, never types a row whose alert direction is unknown, never contradicts
  the alert's own debit/credit side, and never settles transfers, investments or family moves
  (own-money rules still run afterwards and decide those).

Why these numbers: 3 rows is the smallest sample that is a pattern rather than a coincidence. 80%
lets one stray row in five (a refund, a one-off) through but keeps a real split (2 income + 2
expense) asking, so the owner is still asked exactly when the history disagrees.

### Receipt enrichment (#356)

`capture/receipts.py`. A merchant receipt never books; it improves the bank or card debit it paid.

- **Usable receipt.** The sender's DKIM domain is on the merchant allowlist (`trust.MERCHANT_DKIM_DOMAINS`)
  and the order total is proven verbatim in the body by the same `verify.assess` the processor runs
  (re-run from the stored email; integer paise via `amounts.py`). Facts (allowlisted merchant name, total,
  order date, items summary ≤ 120 chars, place) come from the record's encrypted extraction: no new columns.
  An order date outside −45/+1 days of the received day falls back to the received day.
- **Match.** An owner `expense` with `source = gmail`, status `posted`/`needs_review`, the exact total, a
  day within −1/+2 of the order date, and a similar merchant (`normalize.payee_match_key` token overlap
  with the row's merchant/counterparty/title, or a known descriptor such as `RAZ*SWIGGY`, `BLINK COMMERCE`,
  `AMAZON PAY`, `IND*Uber`, `Agoda Company`). One candidate enriches; several pick the closest day; a tie
  or a row that already carries a receipt is left alone.
- **Enrich.** Only a row that is not `user_edited`, through `update_transaction(owner_edit=False)`: title
  `"<Merchant>: <items>"`, Head only when the row has none (the owner's own Head of the model's name,
  never created), tags and place only when empty. Amount, My share, direction and status never change. The
  receipt joins the row's evidence as a `merged` capture candidate and its summary becomes
  `"Swiggy receipt · <items>"`. A receipt with no candidate is still waiting.
- **Waiting and hooks.** `receipts.after_write` is called once at the end of `processor.apply_extraction`
  (a receipt tries the debits; a newly posted or staged debit tries the waiting receipts), inside a
  savepoint, never failing the booking. A receipt waits 7 days from capture; `receipts.backfill` runs at
  the start of each processor pass, tries receipts stored before this shipped once (older unmatched ones
  are marked evidence-only), is idempotent and never touches an edited row.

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
- **Match, don't duplicate.** A reference id is the strongest key (same amount only); then
  account/card + amount + local day + merchant (strong); then the same amount/day
  with an uncertain merchant (medium → staged). Strong matches merge evidence into
  the existing canonical transaction; the unique `(user_id, source, external_ref)`
  on Expenses plus the source-record identity make a retried ingest idempotent. A
  candidate staged as a *possible* duplicate is re-matched when accepted: if a
  strong match exists by then it merges into that row instead of booking a second
  expense. **Two different payment references are two payments:** when both the new alert and
  the existing row carry a payment reference (a UPI RRN or card auth/transaction ref) and they
  differ, the same-amount-same-day match is dropped, so no "again — a separate payment?" doubt;
  a side with no reference keeps the old behaviour (toll keys do not count as references).
- **Shop QR handles are merchants.** `pipeline.looks_like_merchant_handle` (one commented
  pattern list: Paytm/BharatPe/PhonePe `Q…`/`MAB.`/`gpay-…`/`@okbiz…` handles, petrol "filling
  station") keeps them out of `looks_like_person`, so a credit from one asks "spending or money moved?",
  never "spending, family or money moved?". Personal VPAs (names, phone numbers) credits still
  offer Family. (Debits no longer ask either way: see the next bullet.)
- **A plain debit is spending.** In `processor.resolve` (after the owner's payee rule and
  payee history), every proven **debit** books as an `expense` and drops its
  `low_confidence` / `type_unclear` doubts, even when another doubt is open (no account, amount,
  duplicate…): that doubt still holds the row, and answering it posts it as an expense with no
  second question (`processor._plain_debit_is_spending`): shop QRs
  and people alike (personal VPAs, names, phone-number VPAs), so nobody is asked "spending,
  family or money moved?" about money they paid out. Never a credit (incoming from a person keeps
  its income/family/moved question), a toll, an investment confirmation, or a payee rule with a
  type (a Family rule still wins); own-money rules still run afterwards (a self-transfer, a card
  bill). The owner changes it by editing the posted row ("Always for {payee}" teaches a rule).
- **The staged listing hides answered rows.** `GET /api/finance/review` lists a `staged` candidate
  only while its row still waits: a candidate whose transaction is `posted` or deleted is not shown.
- **A candidate follows its row.** Posting a waiting row through `service.update_transaction`
  (an answer in the feed or the Assistant, an own-money or investment pass) or through
  `service._confirm_account` ("Yes, mine", or an alert proving the account) closes every `staged`
  candidate on it (`service._sync_candidates`): `approved` for the owner's own edit, `auto_posted`
  for an automated post, as the requeue does. Putting a posted row back to waiting (an undo) reopens
  the candidate that closed, unless the caller already staged one.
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

### Card statements → facts on the card (#528, #543, ADR-0055 Addendum #9, ADR-0057 card addendum)

A monthly credit-card statement from **any DKIM-trusted bank** (`card_statements.issuer_of` /
`trust.BANK_DKIM_DOMAINS`; the row's `issuer` is the signer's display name, up to 80 characters) with a
PDF whose subject or filename says card is queued as one `finance_card_statements` row by the same
statement hook as a CAS (`processor.handle_statement`; `card_statements.discover` is the backstop).
`card_statements.process_statements` runs after the email pass (`run_after_sync`) and after an unlock
answer, and follows the CAS pass: read pending rows and build the unlock, commit, then fetch / open / read
each PDF in a thread under a timeout, then write and commit. The bytes and the text are discarded; no
table has a column for either.

- **Which card.** The last four from the subject, a filename or the email body (in memory), else the
  card in the PDF's own text, else the owner's only live card at that issuer. Digits are bounded by
  digits, not word boundaries, so a filename that runs them into `_` (`4315XXXXXXXX8003_…pdf`) is read.
  HDFC's filename masks all but the last **two** digits (`5522XXXXXXXXXX49_…pdf`): the statement is
  the one live card at that issuer ending in them (`card_reader.card_tail2`, `resolve_card(tail2=)`);
  two digits never discover a card, and two matching cards mean no card. A new last four
  discovers a `discovered` card account (as an alert would); a statement that names no card with
  several cards at the issuer waits on the `card_last4` fact (see "Statement unlock").
- **Opening it.** The unlock resolver (see "Statement unlock") opens the PDF. Nothing is typed into a
  Money form: the passwords are built from private facts.
- **One model read, grounded by code** (`card_reader.py`, mirrors `loan_reader.py`). Every attachment is
  tried: each PDF that opens is read, a not-a-statement result is only a fallback and the loop goes on, so
  the statement is found wherever the mail put it. The text is masked first (card numbers, PAN, emails,
  labelled phones and every private fact: name, date of birth, **mobile in every printed form** — ten
  digits, with or without `+91`/`91`/`0`, spaced or hyphenated — customer ids and typed passwords). A long
  statement keeps its head (three fifths of the 14,000-character budget) and then the later rows that name
  fees, charges, GST, cashback, reversals, waivers, refunds or `Cr`, and each reward/points row with the
  four rows after it, under a marker; grounding reads exactly the text the model saw. One call per
  statement (temperature 0, nonce-tagged, telemetry stored under purpose `finance_card_statement`). A
  model error costs one attempt and after three the statement is `failed`; **a model failure keeps the
  format that opened the PDF** (the account remembers it).
- **Grounding** (`card_reader.ground`, pure and the trust boundary). An amount survives only when the text
  prints that exact rupee figure; amounts read with a trailing `Cr`/`Dr` and a leading `C`/`₹`/`Rs`/`INR`
  (`card_reader.parse_amount`). A **zero** total or minimum due is kept (a paid-up card), fee and cashback
  lines stay above zero. A minimum above the total is dropped. Dates must be printed and bounded by when
  the mail arrived; reward points must be printed. A fee or cashback row survives only when one printed
  PDF row holds its description and its amount and code agrees with its kind; cashback must pass
  `cashback.says_cashback` on a `Cr` row, so offers and debits never count, and a fee is never a credit or
  a reversal. The card's last four are read by code, never by the model.
- **Waiting.** A statement nothing opens is `needs_password` (`wrong_password` when a typed password
  failed) with a `waiting_on` (a missing fact first, a password last). It is not retried by a later pass
  until an answer requeues it. See "Statement unlock" for the bell item. Statements locked before #543
  recorded no `waiting_on`; with no card attached they were in no bell item and no requeue, so they
  never opened (80 in production). Migration `2026_12_04_requeue_pre543_card_statements` put every
  locked card statement that records nothing to wait on back to `pending` (tracker #2). A statement
  with no card that no format opens still records nothing to wait on; the card match above makes
  that rare.
- **Facts** (`FinanceCardStatement`, per card per cycle; a second `ok` statement for the same
  `period_end` is `duplicate`): period, due date, total and minimum due, `annual_fee_minor` (annual,
  renewal, joining or membership fee), `late_fee_minor`, `gst_minor` (GST/IGST/CGST/SGST lines),
  `cashback_minor` (credited cashback, reward redemption or fee reversal: `cashback.says_cashback`),
  `reward_points` (a closing balance, never a rate or a value) and `lines_json` (`{kind, on,
  amount_minor}` only). Code proves them against the text: every amount must be a rupee figure the
  text states, a minimum above the total is dropped, offers and debits never count as cashback, and a
  statement with no provable total due and cycle is `not_statement`.
- **Dedupe, at read time.** `card_statements.card_facts(db, user_id, account_id)` returns each read
  cycle with its lines matched to rows alerts already booked (same card, amount, direction, within 5
  days; cashback lines only to `cashback`-flagged refunds from #527; each row once), so an alert that
  arrives after the statement still matches. `cashback_statement_only_minor` and
  `fees_statement_only_minor` are what only the statement knows. **This is the read the Bill value
  ledger (#520) uses**: earned cashback for a cycle = the card's cashback-flagged rows + the
  statement-only cashback, and the statement fee lines are the fee Bill's paid.
- A statement never creates, edits or deletes a ledger row, and a fee never creates a Bill by itself:
  it is a suggestion (see Bills).
- **Validated against a real statement: pending.** The reader is tested on synthetic HDFC, ICICI and
  Axis statements in the shape text extraction gives, with recorded model readings; an anonymised real
  statement stays to be added.

### Statement unlock — private facts, formats and the bell (#543, ADR-0058)

Locked card statements, loan reports and CAS PDFs open the same way: `capture/unlock.py`, shared by the
three passes. The owner is never asked to type a statement password up front.

- **Private facts.** What the passwords are made of (first and last name, date of birth, PAN, mobile,
  each card's last four, a customer id per institution, a typed statement password per account or CAS
  scope) is stored as `private` Memory rows (`memory/private.py`, encrypted; "What Jarvis knows" lists
  them as known, never their value). The owner states one to the Assistant (`memory.remember`), adds it in
  What Jarvis knows, or answers the bell. Capture reads **only** private facts; the old
  `finance_settings` and per-account columns are unused and kept only for the migration's downgrade.
- **Try order** (`unlock.prepare`): the format remembered on the account (`statement_pattern_id`); the
  issuer's verified formats (the seed recipes in `recipes.py`, then `statement_formats` rows a statement
  proved); the common fallback recipes (loans); candidate formats from research; the account's or CAS
  scope's own typed `statement_password`. Every password is built in memory; only a format's id is stored.
- **`statement_formats`** (a global table, a recipe is a list of token names and holds no personal data):
  `origin` is `seed` (the table in code), `research` or `learned`; `status` is `candidate`, `verified` or
  `failed`. A researched recipe is `candidate` and becomes `verified` only when it opens a real PDF. Issuer
  keys: card = the DKIM signer's display name ("HDFC Bank"), loan = the lender, CAS = `NSDL`, `CDSL`,
  `CAMS`, `KFintech` (`unlock.CAS_ISSUERS`).
- **Research** (`app/ai/statement_format_research.py`, injected as a `FormatResearcher`): when nothing
  opened the PDF and the issuer has no format of its own, or every one was built and failed, the issuer is
  looked up on the web **once per issuer and kind per 7 days** (a lookup that finds nothing writes a
  `failed` marker row). It sees only the issuer name and the document kind, never a user, a fact or a
  filename, and returns recipes, never passwords. Recipes are audited, built and tried on the same bytes.
- **Learning.** A password the owner types that a recipe built from their facts rebuilds teaches that recipe
  (`learned`, `verified`) and is not kept; a near miss (an unscoped fact off by a typo) replaces the fact
  and returns `corrected_fact.memory_id` for Undo; otherwise the password is kept as the private
  `statement_password` of that account or CAS scope.
- **`waiting_on`** (`finance_card_statements`, `finance_loan_reports`, `finance_cas_statements`, never a
  value): `{need: "fact", field, scope}` when a format could be built but for one missing fact, else
  `{need: "password", account_id | cas_scope, tried: [{format_id, label, source_url, fields_used}]}`.
- **The bell item** (`statement_unlock`, `statement_bell.sync_statement_password_bell`). It mirrors
  `waiting_on` after every statement pass and every answer: **one item per missing `field:scope`**
  however many statements wait on it ("Your date of birth: your X statement opens with it", "… and N more
  open with it", `still_locked` when a saved answer was tried and it came back), and, last, **one item per
  account or CAS scope needing a password**, with the formats `tried` (merged across its statements) and
  the `institution` (card: the signer's institution; loan: the lender; CAS: none; the web saves a
  customer id under it). A locked row from before #543 with no `waiting_on` gets a password item with
  `tried: []`. Items resolve as `approved`, `resolved_by: "system"`, when the statement opens; the owner's
  Dismiss sticks. Statements of archived accounts are skipped. Bell rank 4, answered in place, **never in
  chat**: `POST /conversation/suggestions/{id}/open` is `409 answer_in_bell`. Rows of the
  earlier bell type are retired (`RETIRED_SUGGESTION_TYPES`: hidden, 404 on open).
- **The answers.** `POST /unlock/fact` writes the fact (`set_private`, labelled with the account name for
  `card_last4`), requeues the statements that wait on that `field:scope` (or on a password whose `tried`
  used the field, or were locked before #543), then runs the card, loan and CAS passes in the request so
  the counts are real; **an answer reads at most 2 of its own card statements inline**
  (`INLINE_CARD_READS`), the rest are left to the background pass. `POST /unlock/password` resolves each
  `tried.format_id` (a seed id or a `statement_formats` id), learns or keeps as above and requeues that
  account's (or scope's) locked or unreadable statements. Someone else's account is a 404.
- **Show a tried format (#547, ADR-0058 addendum).** `POST /unlock/reveal`
  `{account_id | cas_scope, format_id}` (`unlock_answers.reveal_tried`) shows the owner, on tap, the
  password one of the item's `tried` formats builds **now**: the same target (`_target`: the account's
  newest statement's keys and context, or the CAS scope, which works with nothing waiting), the same
  facts (`unlock.facts_for` over the current private facts) and the same recipe list the password answer
  matches against, so the value is what capture tries. `recipes.build_all`'s **first** password is
  returned (`{value, missing: []}`, exactly one value); when a fact the recipe uses is gone it answers
  `{value: null, missing: [fields]}` (empty `missing` when what is absent is mail context, such as a loan
  account number). Someone else's account, or one that is not a card or loan, is a 404
  "Account not found."; a `format_id` not among the target's tried formats is a 404 "Format not found.".
  Nothing is stored or requeued; the response (and its 404s) carry `Cache-Control: no-store`; the one log
  line names the user, the target and the `format_id`, never the value.
- **Hard rule.** No private-fact value, identity field or password is logged, returned, put in an
  exception, a view or a prompt, or sent to the LLM; a statement's text reaches the model only after the
  facts are masked.

### Loans (#541, ADR-0057)

Why: the owner wants "how much do I owe" and "is my pledge safe" answered from Jarvis, for any
lender, not one.

- **The loan account.** `FinanceAccount.kind = "loan"` (home, vehicle, personal, a loan against
  securities ...). Its `balance_minor` is what is **owed**. It is a liability: never in Available
  (that sums bank and credit-card accounts only), never in Spent, never money on hand. `loans.py`
  reads it: `loans_response` (one `LoanResponse` per open loan plus `total_outstanding_minor`),
  `loan_label` (one line for the Assistant) and `loans_summary`. `GET /loans` returns the response.
  Every figure besides the balance (limit, can still draw, collateral, cover %, shortfall, EMI, next
  due, rate, other facts) is the newest `ok` report's own and null when the report does not state it.
- **The AI reader.** A lender's loan report is read by the model, not a per-lender parser. The email
  pass routes a PDF mail that is DKIM-signed by a bank or a trusted lender (`trust.loan_signer`) and is
  named like a loan report (triage reason `loan_report`, `kind = statement`) to `loan_report.register`
  (`processor.handle_statement`); `run_after_sync` then runs `loan_report.process_statements` after the
  card pass. One model call per report (`capture/loan_reader.py`); the PAN, email and phone are masked
  first (a ten-digit number is a phone only with a mobile/phone/contact/tel/whatsapp label in the 40
  characters before it; a bare one may be the loan number and is kept).
- **The grounding gate.** `loan_reader.ground` is pure and the trust boundary: an amount survives only if
  the report text states that exact rupee figure (the outstanding also only when it is the figure nearest
  after an owed-label such as outstanding, loan amount, principal or balance, so a sanction figure is
  never read as the balance), a percent only if stated (compared as a number: 8.6 equals 8.60), the account reference and
  lender name only if they appear. Anything else is dropped (null), never guessed.
- **The lender trust table.** `trust.LENDER_DKIM_DOMAINS`, one line per lender (domain to name), beside the
  banks (`BANK_DKIM_DOMAINS`). Only mail signed by a bank or by one of these lenders can set a balance.
  The account's institution comes from the signer, never from the model's lender name. A lender never
  books an expense on its own mail (it is a `merchant` signer for ordinary mail). Adding a lender is
  one table line.
- **Locked PDFs and passwords.** A locked report goes through the unlock resolver ("Statement unlock"):
  the format remembered on the loan, the lender's seed and stored formats (Bajaj, ICICI and Axis have
  their own; the rest get the generic fallback built from name, date of birth, PAN, mobile and the loan
  account number), researched candidates, then the loan's own typed password. Only the id of the format
  that opened it is stored. When none opens it the report records a `waiting_on`: a missing fact is asked
  first, and the password last, as `statement_unlock` bell items answered in place (no Money form, no
  chat). Answering retries that lender's locked reports.
- **Newest report wins.** The report with the latest `(as_of, received_at)` owns the account and sets its
  balance, minus posted transfers into the loan dated after its `as_of` (payments the report could not
  include; never below 0); an older one is `superseded` and changes nothing. Two loans at one lender never
  supersede each other: a pending mail that names no digits is superseded only when the lender has exactly
  one live loan, otherwise it is read.
- **Payments.** A debit to a loan (its last four beside "loan"/"EMI", or the lender's name for a non-bank
  lender; `own_money.classify` with `lender_names` and the debit's `amount_minor`) is money **Moved** to
  the loan, not spending. A name-only match (no digits) also needs exactly one live loan at that lender and
  a debit of at least 10% of its balance or Rs 10,000; a small instalment to the same lender stays as it
  was. A payment lowers the balance only when dated after `balance_as_of` (one on or before that day is
  already in the report); a balance with no date is lowered. Never below 0. `GET /loans` recomputes a
  report's shortfall as max(0, balance - drawing power) once payments took the balance below the report's
  outstanding, and `low_coverage` follows it (the cover % stays as stated).
- **The one-time backfill.** `own_money.loan_backfill_once` (run after `backfill_once`, marker
  `loan-payment-backfill`) moves payments booked before the loan account existed, once per owner. With no
  loan yet it waits.
- **The Assistant.** `finance.summary` carries `loans` (one line per loan from `loans_summary`, quoted
  through `capabilities.finance.untrusted` because the figures came from email) and `loans_label`
  ("₹4,60,000 owed across 1 loan"; null with no loan). No new tool.
- **LoanCard wording.** The Money `LoanCard` shows "Owed" with the lender and "as of <date>", then only the
  figures the report stated (Limit, Can still draw, Collateral, Cover, EMI, Next due, rate). A short cover
  adds "Short by ₹X: the lender may ask you to add collateral or repay".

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
  excluded), and whose subject or attachment name says CAS ("Consolidated Account Statement",
  "CAS", "e-CAS"). The email pass's statement hook (`processor.handle_statement`) queues it and the
  import pass discovers any it missed, so it never waits for extraction. The model reading an email
  as `statement` is not enough on its own: the same signers send AGM and e-voting notices, NPS
  statements (Protean, via `mailer.nsdl.co.in`) and fund notices with a PDF, and those once waited
  on the depository password in the bell. Every pass first retires an unsettled row (`pending`,
  `needs_password`, `wrong_password`, `unreadable`) whose email fails this rule as `not_cas`,
  clears its `waiting_on` and reconciles the bell, so its item resolves. The bank allowlist in
  `trust.py` is untouched. Each such record gets one `finance_cas_statements` row (unique per
  record, so the import is idempotent).
- **Passwords, one scope each.** Depository statements (NSDL/CDSL) usually open with the PAN;
  registrar statements (CAMS/KFintech) with a password the owner chose. The resolver tries the empty
  password (owner-password-only PDFs), then the issuer's seed and stored formats built from the owner's
  private facts (the PAN for a depository CAS), researched candidates, then the scope's typed
  `statement_password` (`cas:depository` / `cas:rta`; the depository one also stripped and in capitals),
  then the other scope's. A statement nothing opens records its `waiting_on` (`needs_password` /
  `wrong_password`) and the bell asks for the missing fact, or last the password, by `cas_scope`. There is
  no CAS password field in settings any more.
- **The pass** (`cas_import.process_statements`, after every extraction pass in
  `processor.run_after_sync` — outside the email pass's write transactions — and in the
  background after an unlock answer): read pending rows,
  the Gmail credential and the unlock, **commit**, then per statement fetch each PDF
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
  A revoked grant stops the pass and leaves the rest `pending`. An answer returns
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

### Places and trips from the evidence (#361)

- **Places are never invented.** The extraction's `place` (card-alert city, FASTag plaza, hotel city,
  ride pickup/drop) survives only if the email text states it (`places.ground_place`, called once in
  `processor.apply_extraction`; a known alias counts, an inferred nearest city does not). Stored places
  are normalised to a city by `places.py`: one curated `CITIES` gazetteer (Vizag, Bangalore, Gurgaon,
  Bombay, Secunderabad -> Hyderabad ... ) and one `PLAZAS` table (FASTag plaza -> nearest city/state, an
  approximation). An unlisted plaza keeps its own name with the region unknown. `normalize_place` uses it
  for every writer (owner, Assistant, capture).
- **Home city** = `finance_settings.home_city` (owner override; `""` clears; Settings drawer "Home city"
  with the inferred value as placeholder) else the city of most posted expenses in the last 90 days
  (toll plazas excluded). `GET/PUT /settings` return `home_city` and `inferred_home_city`.
- **Trips** (`trips.py`) are a derived Tag, not a record. Days with a posted expense whose city is not
  home form a trip; a gap of at most one day without away-spend does not break it, an away hotel row also
  covers the next day (its night). A trip needs two or more days. It is named `<city>-trip` (the most
  frequent non-toll away city; `vizag-trip`), repeats of the same name get `-<mon>-<yyyy>` (the earlier
  trip keeps the plain name). The tag goes on every posted expense/refund inside the window that is away
  from home, or is travel (toll, FASTag, fuel, hotel, flight/train keywords) and not placed at home.
  Rows therefore appear in `month.top_tags` with the trip's span and in the tag filter with equal totals.
- **Owner wins.** `trips.recompute` never touches a `user_edited` row. `trip_opt_out` records that the
  trip tag on a row is the owner's call (they removed it, or wrote one at create); the derived trip never
  adds, changes or strips it. Recompute writes with `owner_edit=False`, is idempotent, and runs on
  create/update/delete of a placed or travel row, on a `home_city` change, and at the start of every
  extraction pass (`finance_service.retrip_owner`) which is also the one-time backfill of rows booked
  before trips existed. A trip tag in the owner's own tags on an edited row can go stale if its trip is
  later renamed; trips are always recomputed from all of the owner's rows.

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
(`HoldingsDrawer`, grouped by kind); the Money settings drawer carries nothing about statements (#543): the private facts live in
What Jarvis knows and the bell asks for what is missing. The `LoanCard` (#541) sits in the Money workspace.
"Needs a look" rows open their question in the Conversation (`useConversation.startMoneyReview`,
then `conversationReveal` shows the rail); the Pane is `viewComponents/FinanceReviewView.tsx`, and
the evidence list is one component (`components/finance/EvidenceItems.tsx`) shared with the drawer.
`/money?filter=review` opens on Needs a look (the bell's "N more on Money"), followed on every navigation;
`?month=YYYY-MM` opens a month. Needs a look is not month-scoped, and its count is the all-months
`total_count` of `needs_review=true`. Opening a 404/409 row says it no longer needs a look; any
other failure says it did not open.

## Tests

- `backend/tests/domains/test_finance_recurring.py` — the pure detector (monthly, yearly, likely yearly,
  price change, stopped, frequent, irregular, refund netting) and the DB seam (owner scoping,
  needs_review/deleted exclusion, spelling join, Head wording).
- `backend/tests/domains/test_finance_windows.py` — payday/months/Bill-occurrence arithmetic.
- `backend/tests/domains/test_finance_bills.py` — yearly Bills in Available, the attached-payment
  rule, paying Expenses per cycle, suggested Bills (#519); `test_finance_bills_yearly_migration.py`
  and `backend/tests/test_capabilities_finance_bills.py` (the Bill tool and its undo).
- `backend/tests/domains/test_finance_renewal.py` (the gate table, the raise, delivery, the four
  answers, the scheduler window) and `backend/tests/test_conversation_finance_renewal.py` (the open
  route, the Pane answers and undo, the context block, the Bill API) (#521).
- `backend/tests/domains/test_finance_bill_value.py` (the pure ledger), `test_finance_value_links.py`, `test_finance_value_links_migration.py` and `backend/tests/test_capabilities_finance_value.py` (#520).
- `backend/tests/domains/test_finance_card_bills.py` (card bills: cycles, running, locked, paid,
  which cards), `test_finance_salary_setting.py` (the precedence rule and `finance.set_salary`),
  `test_finance_balance_notice.py` (salary learned from notices) and `test_finance_after_salary.py`
  (card bills in Available, after salary, a bank-paid card bill counted once, `finance.summary`'s
  after-salary label and Pane) (#558).
- `backend/tests/domains/test_finance_card_names.py` (the subject reader on real subjects, the email
  pass naming a card from its statement or alert mail, the owner's name kept, the `card_name` bell
  item answered by `PATCH`, dismissed, resolved by mail, never for archived or discovered cards) and
  `backend/tests/ai/test_finance_rename_account.py` (`finance.rename_account` and its Undo) (#563).
- `backend/tests/domains/test_finance_tail_balance.py` — an alert that names its account by a
  masked tail ("Account XX947") sets that account's balance; one with no digits never does.
- `backend/tests/domains/test_finance_service.py` — ledger semantics, Available components, trends,
  soft delete/restore, Heads, task budgets, the detached task id and the finance effect.
- `backend/tests/domains/test_finance_money_values.py` — purchase comments to money values: the
  receipt on the row, ordinary comments, rewrite/forget on edit, forget + undo, `memory_enabled`,
  owner scoping, captured rows excluded, and the advice context on the three reads.
- `backend/tests/test_capabilities_finance.py` — registry/scopes, the itemised View, log/update/set-cost
  undo round-trips, filters and validation through the trust-routed capability seam.
- `backend/tests/domains/test_finance_review_bell.py` — Money questions in the bell: one item per
  question, no duplicates on re-run, the cap and `queue_remaining`, self-resolution on every path
  (Money PATCH, delete/restore, account confirm/archive, not mine, pairing-style soft delete, rule
  re-apply), the owner's dismissal sticking, opened-not-approved, bell order, owner scoping and the
  capture path raising items.
- `backend/tests/test_conversation_finance_review.py` — the seed routes, the Pane's answer, chat
  answers' parity with the Money PATCH (option, own words, mine, not mine) and their undo, and the
  per-turn Money block.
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
- `backend/tests/domains/test_finance_gmail_query.py` — the composed search shape and bounds, plus the bank-only extension query.
- `backend/tests/domains/test_finance_gmail_client.py` — DKIM parsing, HTML/PDF normalization and the
  bounded backfill/incremental reads over a fake Gmail service.
- `backend/tests/domains/test_finance_gmail_oauth.py` — connect/reconnect/disconnect/reauth, REST and
  the callback redirect contract, with Google stubbed.
- `backend/tests/domains/test_finance_gmail_sync.py` — evidence-only sync, idempotency, backfill
  resume and handover, history-expiry fallback, the one-time 24-month extension, no network in a write transaction, the scheduler job.
- `backend/tests/domains/test_finance_capture_probes.py` — the security re-review probes: table
  layouts with planted verbs, credits from sender-controlled text, nearest-verb direction, safety
  footers and statement boilerplate on genuine alerts, OTPs hidden in boilerplate, CAS wording.
- `backend/tests/domains/test_finance_capture_triage.py` — pre-triage over the corpus (what never
  reaches the model and why), strict grouping and verb/balance anchoring.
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
- `backend/tests/domains/test_finance_account_proof.py` — the alert's own words confirm the
  account (each proof form), counterparty-only digits / add-on cards / clashing kind or bank still
  ask, no "Not mine" on rows, the ICICI FASTag subject cue (no vehicle; plaza far from the amount;
  every exclusion), and `requeue-v2` (confirms + posts what waited on proven accounts, tolls get
  wallet/Travel/tags/title posted or waiting, `user_edited` untouched, idempotent).
- `backend/tests/domains/test_finance_account_archived_at_migration.py` — `archived_at` up/down.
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
- `backend/tests/domains/test_finance_card_reader.py` (the generic card reader over HDFC, ICICI and Axis
  fixtures with recorded model readings: grounding, dropped invented figures, offers never cashback,
  zero dues, Cr/Dr and rupee glyphs, long statements, every attachment, mobile masking) and
  `test_finance_card_statements.py` (end to end with Gmail stubbed: remembered formats, alert dedupe, the
  fee Bill suggestion, and that facts, passwords, PDF bytes and statement text appear in no response, row,
  log or prompt), plus `test_finance_card_statements_migration.py` and
  `test_finance_card_statement_issuer_migration.py`.
- `backend/tests/domains/test_finance_recipes.py` (the seed recipes), `test_finance_statement_unlock.py`
  (the resolver: try order, research once per week, learning, `waiting_on`) and
  `test_finance_statement_unlock_bell.py` (the `statement_unlock` items and the two `/unlock/*` answers).
- `backend/tests/domains/test_finance_gmail_attachment.py` — `fetch_attachment` decoding, a stale id
  re-found by part id, 401 as reauth, the size cap.
- `backend/tests/domains/test_finance_holdings_migration.py` — the #359 migration up/down.
- `backend/tests/domains/test_finance_cas_real_shapes.py` — the review probes on synthetic
  statements in real pypdf shapes (`NSDL_MESSY`, `CAMS_MESSY`): wrapped folio rows never costed,
  funds in loss kept, one-cell-per-line rows, glued rupee signs, spaced folios, unspaced headings,
  the stock-symbol column, redeemed schemes, partial statements, token-only traces.
- `backend/tests/domains/test_finance_cas_tools.py` — `cas-check` counts-only and read-only,
  `cas-requeue`, the CLI wiring.
- `backend/tests/domains/test_finance_family.py` — family money: never Spent/Came in, sent and
  received reported apart, `direction=family` and comma lists, the side kept on retype, a family
  rule both ways (never a refund/investment/`user_edited` row) with undo, the person-payee answers,
  later mail from a family payee (both sides, duplicate merge, over the self-name rule, never a
  merchant refund), the backfill leaving family rows alone, and the Assistant's log/update/undo.
- `backend/tests/domains/test_finance_family_migration.py` — the family migration up/down (data
  mapped back on downgrade) on the single head.
