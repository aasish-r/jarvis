# Jarvis

Jarvis is a personal life-management product. Its primary interface is a conversation with an assistant that can both answer questions and perform actions across the product modules it exposes — `backend/app/ai/capabilities/coverage.py` records which, and why the rest are exempt.

The product's goal is stated in [`docs/vision/README.md`](docs/vision/README.md); this glossary adds no nouns for it.

## Language

**Conversation**:
The persistent thread of user turns and assistant turns that forms the primary interface to Jarvis, and the entry point to the product.
_Avoid_: Chat, chat log, thread (when you mean the product surface).

**Assistant**:
The single agent that holds the Conversation and executes Capabilities on the user's behalf.
_Avoid_: Bot, orchestrator, worker.

**Capability**:
A discrete action or query the Assistant can perform on the user's behalf, spanning one or more product modules.
_Avoid_: Tool, function, action (reserve "Tool" for the implementation mechanism).

**Coaching Signal**:
A deterministic observation about the user's recorded behavior — a missed block, an overdue task, a busy journal week — produced by a read and stated with its sample size and one question. The coach decides how to say a signal, never whether it is true; at most one is raised per turn and a cooldown/suppression keeps it quiet afterwards. The framework lives in `backend/app/domains/coaching/` (#173); the notification channel and the tasks insights endpoint are not signals.
_Avoid_: Alert, push, insight (reserve "insight" for `GET /api/tasks/insights`).

**Outcome**:
How a day item ended — `done` or `dropped` — with an optional one of the eight reasons. The outcome and its reason live on the item itself: a cancelled block stores `cancellation_reason`, and a skipped task logs the reason on its own task event. There is no separate resolution row, no `moved` outcome, and no stored `missed` (ADR-0034, ADR-0035). A time edit is a plan edit, never an outcome. Planner/tasks write it; the reads live under `backend/app/domains/coaching/`.
_Avoid_: Disposition (the deleted row and workflow), resolution (the removed surface), status (that is the item's own state).

**Unanswered (missed)**:
A planned block whose own end has passed and which has no `done`/`cancelled` statement. It is **derived for display**, never stored, and there is no `missed` status in the schema: the auto-miss sweep was removed in ADR-0034 and the last stored values were migrated in ADR-0035. The tick or the cancel control answers it.
_Avoid_: Auto-missed, failure (nothing was failed; the item is unresolved).

**Missed**:
A recurring occurrence whose scheduled day plus a two-day grace passed without the user marking it, so the product closed it as skipped. Shown quietly as "Missed" with its own provenance; a user's own skip stays "Skipped". The only machine-written outcome in the product, and only for recurring occurrences (ADR-0038, a narrow exception to ADR-0034).
_Avoid_: Failed, lapsed, broke the streak, overdue (that is the due-date signal).

**Deferral**:
A task-level decision to move a task to a later day (`tasks.defer_task`). There is no block-level deferral: rescheduling a block is a plan edit, snoozing is a nudge, and a block that did not happen is cancelled. "Moved" is not an outcome, so a deferral is never counted as a resolution.
_Avoid_: Moved (the removed disposition outcome), carry-over.

**Check-in**:
The one automatic end-of-slot prompt: a planned focus block that ends without an outcome gets a single push at `ends_at + 10 minutes`; tapping it selects the day and highlights the item in the planner, where its tick and cancel controls are. Dismissing writes nothing and the item stays unanswered. Completing a focus block — from the tick — opens the existing focus check-in ratings/note, which can be skipped. Done, cancelled and in-progress blocks get none, all-day tasks get none, and it replaces the batch day close rather than asking about every item at once. Scheduling lives in `backend/app/domains/planner/service.py` (#209); the focus check-in is `SessionFeedbackForm`.
_Avoid_: Reminder (that is `task_reminder`/`slot_lead`), check-back (bell only), day close.

**Check-back**:
An overdue task surfaced as a bell item the day after its due date, which opens a user-initiated conversation when the user taps it and is never a push or a reply prefix. Opening is not consuming: the task resolves only through completion or cancellation, and two ignored check-backs silence it for 30 days. Domain: `backend/app/domains/suggestions/check_backs.py` (#183).
_Avoid_: Reminder, nudge, follow-up (in prose they are fine; the stored item is a check-back).

**Daily digest**:
The coach's at-most-three observations for one local day, each worded as a question that names its subject ("“Renew passport” has waited 55 days. Still want it?"). Since #549 it is no longer a card: on the journal page its rows are **Journal prompts**, and the Android client still answers them with Done/Dropped. An unanswered item of either source carries over to the next day exactly once and then expires; the carried date is never shown. It excludes check-backs (bell only). Rows: `coaching_digest_items` (`source` coach | journal; status pending | answered | accepted | retired | expired). Domain: `backend/app/domains/coaching/digest.py` (#186, ADR-0059).
_Avoid_: Inbox, feed, summary (the daily reflection is the summary's prose, not the digest), digest card (retired).

**Journal prompt**:
A question shown on the journal page: a coach observation from the Daily digest, or a reflective question the Assistant raised while reading the entry. Up to three sit above the editor while the entry is empty and move below the text once it has any. Tapping one writes it into the entry as a plain-text "Jarvis asked: …" line and the owner answers beneath it; that line is Jarvis's question, never quoted as the owner's words. A later read retires a prompt the owner's writing already answered. Rows: `coaching_digest_items`; the line format: `backend/app/domains/journal/asked_lines.py` (#549, ADR-0059).
_Avoid_: Suggestion (that is the bell), nudge, journaling prompt card, Done/Dropped (Android only).

**Journal margin**:
The right column of the journal page, holding the entry's **Journal notes**, each level with the line that caused it. It follows the task board's Coach margin pattern. When the window cannot fit the Conversation, the entry and the margin side by side, it folds into one line under the editor ("3 things from this entry") that opens the same notes. Nothing from the journal posts into the Conversation (#549, ADR-0059).
_Avoid_: Receipt ("Jarvis added N items", retired), sidebar, activity log.

**Journal note**:
One thing Jarvis took from a journal entry when the Assistant read it, with its exact source line. It is **done** (applied through the same Capability the Conversation would use; Undo · Discuss), or **needs your OK** (`needs_ok`: the item is unclear, so it offers one-tap choices, or the trust spine staged a destructive write, so it offers Approve/Reject); afterwards **undone**, **resolved** or **declined**. Later writing can settle a needs_ok note, and editing its line corrects its action; deleting a line undoes nothing. On a past day every note is needs_ok. Rows: `journal_notes`; the reader is `backend/app/ai/journal_reader.py` (#549, ADR-0059).
_Avoid_: Note (that is the Notes domain), receipt, suggestion, extraction item.

**Day line**:
One quiet line of coach state composed by the server from the day's outcomes, tasks and declared free time, e.g. "2 done · 1 dropped · free 15:00–17:00". It is a read, not a signal: hidden entirely at zero, never a card, never a drill-down, never duplicated by the digest. `GET /api/coaching/day-line` (#199/#200).
_Avoid_: Status bar, banner, ticker.

**Weekly review**:
The four-step weekly surface: the week's counts (never a score), one pattern with its sample size, exactly one change, and next week's behaviour (behaviour, anchor, bad-day minimum, if–then). It is resumable, has no milestone rung and no fifth step, and the behaviour is an ordinary slot series with a separate contract row. It is offered only at the weekly moment — beside the week's reflection, where the moment's week is the one under review — and a started review stays resumable on later days; a plain read never creates one. Domain: `backend/app/domains/coaching/review.py` (#188).
_Avoid_: Retrospective, weekly report, WOOP wizard.

**Coach Method**:
One optional, named strategy the coach may use — anchor + if–then, smallest step, obstacle contrast, coping plan or fresh start — stored per user so the model never proposes one that is switched off. The four core rules (ask don't prescribe, reason-bearing resolution, honest numbers, no shame mechanics) are structure and cannot be switched off. Domain: `backend/app/domains/coaching/methods.py` (#184).
_Avoid_: Style, persona, prompt.


**Effect**:
A declaration attached to a write naming the resources it made stale (for example `dayPlan:2026-09-16` or `tasks`), so every surface that reads them can reconcile. The write declares consequences through one typed seam (`EffectResource` + `write_effect`); the client owns which query keys each resource covers.
_Avoid_: Event, signal, notification (reserve those for the notification channel).

**Clock**:
The user-local time seam (`backend/app/core/time.py`): `today`, `now`, `day_bounds`, and `week_bounds` resolve the user's timezone, and `CapabilityContext` carries an optional `today` so a turn can stay consistent across a local midnight. Data is never bucketed by server-local `date.today()` or UTC midnight.
_Avoid_: Server time, UTC date.

**View Component**:
A frontend UI module the assistant can surface in a Conversation to render an answer, such as a weight-trend chart or a health-issue list. It opens in the Side Panel by default.
_Avoid_: Widget (retired), component.

**View Component Host**:
The single seam (`frontend/src/viewComponents/ViewComponentHost.tsx`) that resolves a View Component id and renders it in either Side Panel form. It injects the component id, its action allowlist, and — in the Workspace form only — the optional Workspace affordances, while `useViewActionInvoker` owns the shared busy/pending/result action state.
_Avoid_: Renderer, wrapper, container.

**Side Panel**:
The persistent zone beside the Conversation where the Assistant renders the View Components relevant to the current line of thought. It has two forms: the **Pane** (narrow) and the **Workspace** (expanded). The user does not navigate within it; to go deeper they ask again, which replaces the Panel Set.
_Avoid_: Drawer, canvas, panel stack.

**Pane**:
The narrow form of the Side Panel. Holds the Panel Set. A Pane is not a dead view: it may be interactive, including drag and resize (the day-calendar Pane is), while deep navigation still belongs to the Conversation. On Home the Pane covers the Home screens until Home is pressed; it then waits behind the chip "Jarvis is showing: X ›".
_Avoid_: Sidebar, drawer.

**Home screen**:
One swipeable page of Home (`/`). Screen 1 is Today and always exists. Later screens exist only because the owner added a View Component to them (Add to Home, stored in `UserSettings.surfaces.home`). Health keeps its own added views the same way (`surfaces.health`, Add to Health).
_Avoid_: Dashboard, widget page.

**Slim rail**:
The collapsed Conversation: a 56px strip beside the page with a "J", an expand chevron and, when a reply arrived while it was collapsed, an unread dot. The chevron in the Conversation header collapses it and Ctrl+. toggles it on any page, also while typing. It is one remembered choice (desktop), not per page; below `md` the Conversation is a Drawer opened from the top bar's menu instead (#572).
_Avoid_: Minimised chat, hidden Jarvis panel.

**Workspace**:
The expanded form of the Side Panel, used for surfaces that need room (the Planner grid, the Tasks board). The Conversation can collapse to the slim rail but is never dismissed.
_Avoid_: Page, full-screen view.

**Panel Set**:
The set of View Components the Assistant currently shows in the Side Panel for the current line of thought. A turn that renders any View Component replaces it; a turn that renders none leaves it in place. A turn that changes something renders only what it changed: what it read on the way (to find an id) is not shown.
_Avoid_: Focus, view set, results (Focus collides with focus sessions).

**Slot**:
A planned time block on the Planner (`time_blocks`; a repeating slot is a `slot_series` plus its materialized occurrences). It has one of two kinds: a **focus block** is work the day asks of you — a coaching day item with an end-of-slot check-in and a focus-trend entry — and a **meeting** is a fixed-time block that is the shape of the day rather than work you keep or drop. Tasks attach to either kind, and the kind is not derived from the content. `task`, `break` and `personal` were retired as kinds (ADR-0050). A slot ends one of two ways besides done: **cancelled** (a drop: it did not happen, it stays in the record with its reason) or **deleted** (it should never have existed: it leaves every surface and Undo brings it back; ADR-0064).
_Avoid_: Event, calendar entry (a Google Calendar event is a separate read), block type, task block.

**Focus session**:
A `focus` time block the user worked through rather than only planned. The tense picks how it is written (ADR-0065): focus going on now is started live (`planner.start_focus`, with a title, life area, an optional length and an optional earlier start); focus that is over is ended or recorded by `planner.finish_focus` — with no times it ends the running session, with a length or times it records a `done` session (a length alone ended now: "I just finished 30 mins on this"); later focus is a planned focus block (`planner.create_slot`). A running session that overlaps a reported one is that session, so it is closed as reported rather than duplicated. Tasks named when it starts attach to it, and tasks can be linked to a session that is already running (`planner.update_slot` or the Planner's content-only session editor); the session keeps its own title and life area while the timer runs, and only Finish writes its end.
_Avoid_: Pomodoro, timer, countdown (it is not a timer), focus block (that is the planned kind).

**Distraction**:
Tracked-app or tracked-site use during a focus block (its planned window, or a focus session the owner started), and nothing else. Tracked use outside every focus block is "where your time went": neutral minutes and opens, never distraction, and it is never paused or asked about. Domain: `backend/app/domains/mental/` (#557).
_Avoid_: Screen time, doomscrolling, lost time (as the word for use outside focus), slip.

**Pause**:
The in-focus interruption that asks "What pulled you here?" when a tracked app opens on the phone or a tracked site opens in Chrome while a focus block is running. It never blocks: Back to work, Skip and a typed answer all let the app open, and an answer opens it for 5 minutes without pausing again. Jarvis replies with one next step, and the answers group into **themes** in the owner's own words. Outside focus nothing pauses. Domain: `backend/app/domains/mental/pause.py` (#557).
_Avoid_: Block, lock, nudge, intervention, insight. The page says "Next to try" for the pattern it proposes, because Suggestion is the bell.

**Used for work**:
A tracked app or site whose category is `professional`. It never pauses and is never distraction: its time inside a focus block counts as focused time. Set per tracked item in Settings › Digital wellbeing, or from a theme's "Mark as work" idea (#557).
_Avoid_: Whitelist, allowed, exempt.

**Focus habits** are gone (#557): the checklist (Phone away, 10m meditation, Site blocker on) and its tables were removed with no export. **Habit** now only means a goal-linked recurring task.

**Memory**:
Something durable the owner told Jarvis in their own words — a person, a
recurring schedule, a preference, a **rule** ("no meetings before 10") or a
**lesson** ("I focus better before lunch") — stored with provenance and the
owner's quote, and, for schedules, a weekly recurrence (weekdays, optional time)
used only to derive the next occurrence or the days a rule applies. Its **kind**
(fact, preference, rule, lesson) is a display label. Its **domain** ("Used when")
decides when it reaches the model: **Everywhere** every turn (at most 8, before
the clock); **Planning**, **Money**, **Health** and **Food** attached to that
domain's tool results; **Looked up** only through `memory.search`. Memories are
written only from the owner's own words (chat, journal or block feedback); the
user can edit, move or forget any of them in Settings › What Jarvis knows
(`/settings/memory`), or in the Pane by tapping the "Saved under <group>" marker
the save leaves under the Assistant's reply (#556). Memory
is knowledge, never an action or a permission: a rule is mentioned once, then the
owner's ask is done; a "when X happens" ask schedules a **one-off** task at the
fact's next occurrence. Domain: `backend/app/domains/memory/` (#290, #552,
ADR-0048, ADR-0060).
_Avoid_: Note (that is the Notes domain), Learning and Guideline (both are
memories now: a lesson and a rule under Planning), digest (memories load by
domain, not as one per-turn list), context, vault.

**Money value**:
A Memory in the `money` category (source `finance_note`) distilled from the owner's
Comment on an Expense when it states a durable spending value ("willing to pay ~2x
usual for special-occasion clothing"). It is saved automatically and shown as a
"Remembered" receipt under the Comment with an X to forget; ordinary comments produce
none. The Assistant weighs money values, with the **usual price** (the median My share
for a Head, tag or payee), when the owner asks about a purchase. ADR-0048 addendum.
_Avoid_: Rule, budget, limit, preference (a Memory category of a different kind).

**Private fact**:
A detail Jarvis keeps encrypted in Memory and uses only in code, to open locked statement PDFs: the
owner's first name, last name, date of birth, PAN and mobile number, a card's last four digits (per
card), a bank's customer ID (per institution) and, as a last resort, a statement's own password (per
card or loan account, or per CAS scope). Its label ("Date of birth", "HDFC Regalia card") is shown in
"What Jarvis knows" with the value hidden until the owner taps Show on that row (or on a bell item's
"Jarvis tried" line), one at a time and only briefly. Otherwise the value is never logged, listed by an
API, shown in a view, Pane or turn context, or sent to the LLM: those reads say only that it is known. Jarvis asks for one
in the bell only when a statement needs it, or saves it when the owner states it in the Conversation.
Replaces the write-only Statement identity typed into Money settings. ADR-0058 (and its #547 addendum).
_Avoid_: Statement identity (retired), profile, KYC, credentials (it is not an account login),
secret (too broad).

**Limitation**:
A distinct user intent the assistant could not fulfil because no Capability matched. Similar Limitations are auto-merged and counted by frequency to signal demand.
_Avoid_: Error, bug, failure.

**Widget**:
Retired. The read-only backend aggregations once served under `/api/widgets` for the Companion Rail; deleted in #578 because nothing read them. Re-surface any such read as a View Component.
_Avoid_: Widget for any live surface; say View Component.

**Companion Rail**:
The former right-hand stack of read-only Widgets, deleted in the refactor (ADR-0017) and replaced by the Conversation as the product's primary surface. Read-only aggregations now arrive as View Components.
_Avoid_: Rail (when it could be confused with the Conversation).

**Task Filter**:
The one declarative task predicate — status, priority, life area, goal, due/created/scheduled windows, free text, recurring or not, or an explicit set of task ids — consumed by every task read and by bulk writes. The same value the Assistant fills as tool arguments and that natural-language search parses a sentence into.
_Avoid_: Query, criteria, view (a Filter is one value; a view is a rendering of it).

**Recurring task**:
A task that comes back on a schedule: a repeat rule plus one ordinary task for each scheduled day. Every day's task is its own record, so whether the task was done that day is visible; the rule itself lives on an internal anchor the user never sees. When it is linked to a goal it is presented as that goal's **Habit**. A rule is either **date-set** (named days) or a **quota** ("3 times a week/month, any day", no named day).
_Avoid_: routine (as an object), series (as a user-visible noun), repeating commitment (a recurring task is the substrate; **Habit** is the goal-linked view).

**Occurrence**:
The ordinary task that stands for one scheduled day of a recurring task. It is a task in every respect — status, reference number, reminders, soft delete — and is never a separate user-visible object.
_Avoid_: Instance, clone, series item.

**Habit**:
A recurring task linked to a goal, presented as that goal's habit — the days it plans this week, the days done, and the days left. It is a **view**, never a table, status or column: every number is derived from the goal-linked series and its occurrence rows. A one-off task is not a habit. Stopping the repeat (or removing the goal link) ends the habit while the history stays. The user-facing word is Habit; the data layer still calls the additive payload field `commitments` (ADR-0046).
_Avoid_: Habit object/table, tracker, streak, habit log, commitment (as the screen word).

**Condition**:
Something the owner is dealing with over time (back pain, type 2 diabetes, anxiety), physical or mental, open or resolved. Stored as a `HealthIssue`; the screen word is Condition. Aliases and merges keep one condition per real thing. A Condition gets one Health card. Domain: `backend/app/domains/health/`.
_Avoid_: Issue, concern, ailment (as the stored noun), tracker.

**Episode**:
One flare-up or occurrence of a Condition on a day or span, with severity, what was tried and how it went, and attachments (photos, reports). Stored as a `HealthOccurrence`.
_Avoid_: Entry, log, incident, symptom record.

**Health card**:
One trend card on the Health page, under **Trends**: a title and a trend headline (Weight the latest weigh-in, Food the average kcal over its logged days, Sleep the average night, Steps & workouts the active days over its 12 weeks, a Condition its episodes this week), one sentence, one chart with its range named (the day picked in the **Health day** strip is marked in it), and a footer. A card carries no single day's figure; that is the Health day's. Weight, Food, Sleep, Steps & workouts, Cycle and each open Condition are Health cards. It is a **view**, never a table: a card appears the first time its kind of data exists and is computed on every read. The only stored state is the viewer's Pin to top / Hide arrangement (`UserSettings.health_page`). A goal with a `measure` decorates the card it tracks with a target line, progress and its Habits (#555, ADR-0061).
_Avoid_: Widget (that is the Home Panel Set), tile, tracker, module, dashboard section.

**Health day**:
The top of the Health page (#581): a week strip of 7 day pills ending today (a dot marks each day with anything logged; ‹ › moves the picked day by a week; Today comes back) and one Day card listing everything logged on the picked day, inline: meals with the kcal and protein totals, sleep, steps and workouts, weight, condition episodes and the cycle day. The strip is the only place a day is picked; the picked day is in the address (`/health?day=…`). Read: `GET /api/health/page/day`.
_Avoid_: Day line (that is the coaching line), Today line, daily summary, day view.

**Goal measure**:
What a health goal's progress is read from: `weight`, `sleep`, `steps`, `workouts` or `kcal` (`Goal.measure`). With a measure, the goal's current value is derived from logged data and never typed in; without one, progress stays manual (#555, ADR-0061).
_Avoid_: Metric goal, linked tracker.

**Health prompt**:
Up to three short lines above the composer while the Health page is open, built from the owner's data ("Log dinner", "Why am I short on protein?"). Tapping one fills the composer and sends nothing; nothing posts into the Conversation. At most one is a tip about a capability not yet used; a tip is never offered on two visits in a row and retires once used (#555).
_Avoid_: Suggestion (that is the bell), nudge, onboarding tour, Journal prompt (the journal's own questions).

**Progress note**:
A dated note recorded against one goal, date and text only (no mood rating): "ran 8 km, knee fine". It arrives from the Journal's extraction, the Assistant, or the API, and is shown only in the goal's **Progress notes** feed on the Goals page (newest first, including its sub-goals'), never in the History day panel. It is not a **Note** (the Notes module's candidate item) and not a Comment. Stored as `goal_progress`.
_Avoid_: Note (as the bare word), win, evidence, proof, journal entry.

**Repeat rule**:
The schedule behind a recurring task. Two shapes: **date-set** — daily, weekly by weekday, or monthly by day of month, with an interval and an optional end (a date or a count); or **quota** — a target count per Monday-anchored week or calendar month ("3 times a week" / "3 times a month") with no named day, where any day counts and logging writes an ordinary done task. A log row counts the sessions on its day (two sessions are one row with count 2). It is edited through the task's repeat control, or from the Goals habit row through the series-addressed write; clearing it stops future occurrences.
_Avoid_: Recurrence, RRULE, template, habit object.

**Soft delete**:
Removing a task by stamping `deleted_at` rather than deleting the row, so it leaves every read but stays restorable until purge. The Conversation's undo and the Trash are the recovery paths.
_Avoid_: Archive (that is a status the user chooses, as with goals), hard delete.

**Trash**:
The set of soft-deleted tasks. Not a page: it is reached by undoing the action that deleted them.
_Avoid_: Bin, recycle.

**Bulk action**:
A Capability that applies one operation — delete, complete, update, reschedule, defer — to every task matching a Task Filter. A destructive bulk action stages a single confirmation carrying the match count and criteria; a non-destructive one auto-applies and is undoable as a batch.
_Avoid_: Batch, mass update, bulk job.

**Natural-language search**:
The filter-bar mode that turns a typed sentence into a Task Filter, so ordinary language and the Assistant's tool arguments produce the same narrowing.
_Avoid_: AI search, semantic search (it is not embedding retrieval).

**Note**:
A candidate item or reference material: a titled piece of free text with an optional link, living in exactly one Note List and carrying any number of Tags. A saved recipe or article is a Note, and so is a candidate the user is considering ("maybe grow medicinal plants") — its own Note, never one prose Note that lists several. A Note is not a commitment: only a Task is. Its state ("explored", "dropped", "considering") is a Tag in the user's own wording, never a typed field and never a deletion. ADR-0027, ADR-0053; ADR-0052 is superseded for capture semantics.
_Avoid_: Idea domain, entry, bookmark, Task (that is a commitment).

**Comment**:
An annotation on exactly one parent — a Task or a Note — carrying free text plus optional photos, for thoughts, things to try, progress, or anything that belongs to that object rather than to the user's backlog. It is append-only and never a Note or a Task itself; the Note item stays the thing being considered. Domain: `backend/app/domains/comments/`.
_Avoid_: Message, reply, update, note (that is the item).

**Note List**:
The single home a Note belongs to: a named container of Notes, with a description and links to tasks. A Note cannot be unfiled and cannot belong to more than one.
_Avoid_: Folder, notebook, collection, category, plain "List".

**Lesson**:
A Memory of kind `lesson` under Planning: something the owner learned about how they work, in their own words ("I focus better before lunch"), saved from chat, a journal entry or block feedback with the quote it came from — never as a Note or a Note List. It replaced the Learning store and its followed/drifted evidence (#552).
_Avoid_: Learning (the retired store), insight, takeaway, evidence. A Note is reference material, not a Lesson.

**Tag**:
A free-form label on a Note, used for grouping and — by convention only — for state such as `tried`, `explored`, `dropped` or `considering`. There is no reserved namespace and no typed status field; state is whatever wording the user uses, and the Assistant reuses an existing Tag spelling when intent matches rather than inventing one (ADR-0027, ADR-0053).
_Avoid_: Label, category, status, field.

**Board card**:
A Task rendered as one sticky on the whiteboard: its zone from the scheduling
fields, its order from `board_rank`, its tint from `note_color`, and its
provenance from `added_by`. The board is a view over tasks, so a board card is
not a Note and has no separate record. Domain: `backend/app/domains/tasks/whiteboard.py` (#219).
_Avoid_: Note (that is the Notes domain), sticky, tile.

**Zone**:
One of the board's four regions: TODAY, THIS WEEK, SOMEDAY or CROSSED OFF.
They sit in two rows — TODAY beside CROSSED OFF, then THIS WEEK + SOMEDAY on a
second row that starts folded behind one control, so the day reads before the
rest. The fold is a view state, never board data. Membership is derived by the
board read from `scheduled_date`/`status`, not stored; a drop into a visible
zone performs the matching task write. Domain:
`backend/app/domains/tasks/whiteboard.py` (#219).
_Avoid_: Column (that is the status board), lane, bucket.

**Carried card**:
An open card still in TODAY because its `scheduled_date` is before today; it
stays there with a quiet "carried N days" mark and the board never re-dates or
moves it at midnight. Domain: `backend/app/domains/tasks/whiteboard.py` (#219).
_Avoid_: Overdue (that is the due-date signal), rolled over, stale (that is the
`task_stale` signal's word for a long-parked card).

**Coach margin**:
The whiteboard's read-only coach surface: at most one grounded observation, one
ephemeral ambient line and up to two proposals. It is not the
Conversation and not a Widget; the observation renders at every push
level while the ambient line and suggestions need `Initiation.BOARD`. A
proposal names a card that already exists: an actionable one (`carried`,
`quick_win`) offers one board gesture on that card, while a decision one
(`stale`, `overcommitted`) offers Discuss only. Accepting never creates a task.
Domain: `backend/app/domains/coaching/board.py` (#222).
_Avoid_: Coach panel, feed, notification area.

**Backlog drawer**:
The board component that opens over SOMEDAY to review and reorder the backlog in
Coach order (default, with a one-line reason per card) or My order. It only ever
reorders SOMEDAY; TODAY is always manual and THIS WEEK is date order. Domain:
`frontend/src/components/BacklogDrawer.tsx` (frontend, #223).
_Avoid_: Side Panel, backlog page, task list.

**Canvas focus**:
The board state where the Conversation collapses to its slim rail so the canvas
gets the room, via the top bar's Jarvis toggle and reversed by the rail's Show
chat, with an unread dot on the rail. It belongs to the board screen only: the
**Put today on the calendar** handoff navigates to the Planner Workspace, where
the shell's ordinary Workspace rules take over. Shell:
`frontend/src/components/AppShell.tsx` (#223).
_Avoid_: Fullscreen, distraction-free mode, hide chat.

**Money**:
The owner's money surface inside Jarvis: a normal Workspace page and Assistant
namespace over bank and credit-card accounts, expenses, heads, bills and one
Available number. It is a domain in the product, not a separate app, mode, tab
tree or second ledger. Domain: `backend/app/domains/finance/`.
_Avoid_: Finance app, budget, wallet, money mode, net worth.

**Money on hand**:
The sum of the owner's tracked bank-account balances — the positive starting
figure of Available. Credit-card outstanding is never part of it: Available
subtracts card bills (see Bill);
cash, savings and investments are not part of it, nor is a wallet (any prepaid
balance the owner spends from: a FASTag, named "ICICI FASTag TG08BG5569" and keyed by
the vehicle number, or the Amazon Pay balance; account kind `wallet`), and a manual cash spend is recorded without
moving it.
_Avoid_: Balance (every account row has one, and a card's is what it owes), net
worth, total cash.

**Expense**:
One real-world payment recorded in Money: the total paid, the owner's My share,
the date, the account, the Head, an optional One-off flag and a plain note. Only
My share counts in spending, trends and a task's Actual cost. Any non-spending
ledger row is a Transfer, an Investment, a refund or income, never an Expense.
_Avoid_: Transaction (the ledger row that also covers transfers, investments,
refunds and income), purchase, spend, bill.

**My share**:
The part of an Expense that is actually the owner's when other people will pay
some of it back; it defaults to the total paid and is the only amount spending,
Heads, trends and a task's Actual cost count. The remainder is a plain note —
there is no receivable, person, group or settlement ledger. The Comment says who it was
for ("for dad"), and a ₹0 share reads "Not yours" in the list. Domain:
`backend/app/domains/finance/`.
_Avoid_: Split, receivable, owed, debt, settlement, reimbursement.

**Head**:
The owner's expense category — Fuel, Groceries, Dining, Rent, Car — owned per
user, seeded with defaults and editable; an Expense has exactly one, spending and
trends group by Head, and the Assistant suggests one and learns from corrections.
Domain: `backend/app/domains/finance/`.
_Avoid_: Category, Tag (the cross-Head label; an Expense has one Head and a few
Tags), label, budget, account.

**One-off**:
A boolean property of an Expense marking an irregular spend (a car service, a
flight) so spending trends can show regular and one-off spending separately. It
is a property of the expense, not a budget, a second expense or a status.
_Avoid_: Exceptional, non-recurring, extra, miscellaneous.

**Cashback**:
A boolean property of a refund marking a credit on a credit card that is card
value rather than money back from a merchant: cashback, a reward-points
redemption or a fee reversal. Capture sets it only when the alert's own wording
proves it; the owner can flip it. It stays on the card account that was
credited and lowers total Spent, but it belongs to no Head. It is a property of
the refund, not a type, a second transaction or a Head.
_Avoid_: Reward, rebate, bonus, discount.

**Recurring**:
A payee Jarvis derives as charging on a monthly or yearly cadence at a similar amount,
from the history of its payee match key. It is never stored or marked by hand, and a
single likely-yearly charge ("Annual fee") is only a suggestion, not Recurring.
Domain: `backend/app/domains/finance/recurring.py` (#524). Not a Recurring task
(a repeat rule on a task).
_Avoid_: Subscription (as a stored type), repeating, regular, Bill (a Bill is declared).

**Transfer**:
Money moving between the owner's own places — a credit-card bill payment, a
bank-to-bank move, a load into a wallet the owner tracks (a FASTag recharge or an Amazon Pay
top-up, whose payments are the spending), or a payment to a Loan (bank -> loan account) —
recorded in Money but never counted as spending or income.
The row may name the other own account it went to. Cash is not a tracked place.
The month shows transfers as **Moved between yours**. Domain:
`backend/app/domains/finance/`.
_Avoid_: Payment, expense, income, wallet load.

**Moved between yours**:
The month's total of Transfers — money that only changed which of the owner's
own accounts or cards holds it. It is shown beside Spent, Invested and Came in so
a large self-transfer or card-bill payment is visible but never alarming; it is a
read, not a stored number. Both sides of one move (the debit and the
other account's credit) are one row, so a move counts once. Domain: `backend/app/domains/finance/`.
_Avoid_: Transfers out, outflow, spent, internal spend.

**Probably spending**:
An estimate, shown beside Spent and never part of it, of the waiting rows that are
most likely real spending ("probably + ₹42,000 waiting on you"). A waiting row
counts only when it is an expense whose staged reasons are all ordinary "could not
confirm" ones — not a type or own-money question, a possible repeat, an unproven
amount or a declined mail — and its wording does not read as money moved. Spent
stays proven-only; the Assistant says "probably" and never adds it to Spent. Domain:
`backend/app/domains/finance/` (#526).
_Avoid_: Projected spend, forecast, pending spend, Spent including waiting.

**Family** (money):
A ledger row type for money sent to or received from family — support to parents,
a sibling paying back — that is neither spending nor income. It never counts in
Spent or Came in; the month shows it as one quiet line, **sent** and **received**
side by side (never netted, so money both ways stays visible). A family row keeps
which way it went (`flow`); marking a row Family keeps the side of the type it had.
Marking one payment from a payee as Family can teach a payee rule that makes that
payee's later payments either way Family too, but never a refund or an
investment. Family is about the other person, not the owner's own accounts: a
relative is never a Moved-between-yours transfer. Domain:
`backend/app/domains/finance/`.
_Avoid_: Gift (a spending Head), transfer, loan, receivable.

**Investment**:
A ledger row type for money the owner puts into a platform they still own it on
— a SIP, a broker top-up, a PPF/NPS deposit, an FD. It is tracked as the month's
**Invested** (by platform, from the row's counterparty) and never counted as
spending or income. An investment platform may also be an account of kind
`investment`, which is never part of Available. Money credited back from a
platform (a redemption or payout) is income tagged `redemption`, under Came in. Domain:
`backend/app/domains/finance/`.
_Avoid_: Saving (the habit, not the row), expense, transfer, Holding (what the
owner holds, not what they put in).

**Holding**:
What the owner holds — one instrument (share, ETF, fund, bond) in one demat
account or folio, with its units and value as of the last CAS (Consolidated
Account Statement) of its scope: depository (NSDL/CDSL) or registrar
(CAMS/KFintech). A newer statement of the same scope replaces the scope's
holdings; an older one changes nothing. Read from the statement and proven by
units × price = value, never priced live, and separate from Investment rows,
which record money put in. Domain: `backend/app/domains/finance/` (#359).
_Avoid_: Portfolio value, net worth, live price, investment (the money-in row).

**Loan**:
An account of kind `loan` the owner owes to a lender — today the loan against
securities with Bajaj Finance, keyed on the lender's loan account number. Its
balance is the **outstanding** owed (the report's "Loan Amount"); it also shows
the **pledged value** (the market value of the securities held as collateral),
the drawing power, interest and charges due, and the report's own safety
figures: a **shortfall** or a DP-to-loan below 100% means the loan is short.
The lender's newest valuation report sets the figures, the way the newest CAS
sets Holdings; an older report changes nothing. A payment to the lender is a
Transfer (Moved, bank -> loan) that lowers the outstanding, never Spent;
interest and charges are recorded on the loan, never booked as spending; and
the outstanding is never part of Available. Domain:
`backend/app/domains/finance/` (#541).
_Avoid_: Head (a Loan Head would count principal as Spent), debt category,
liability, EMI.

**Tag**:
A short lower-kebab label on a ledger row (`car`, `vizag-trip`) that cuts across
Heads; a row has one Head and at most eight Tags. Tags are normalised the same
way wherever they come from (the owner, the Assistant, capture), and the month
shows the top spending tags with their first and last day. A trip is a derived
Tag, not a record (see **Trip**): the Vizag trip is every row tagged `vizag-trip`. Domain:
`backend/app/domains/finance/`.
_Avoid_: Head, category, label, trip object, Note tag (the Notes domain's own
free-form label).

**Place**:
The city a payment happened in ("Visakhapatnam"), stored on the row as a plain
string and normalised through a curated gazetteer (Vizag -> Visakhapatnam; a
FASTag toll plaza -> its nearest city, or its own name when unlisted). It comes
only from the email's own text, never from a guess or the phone's location, and is
dropped when the email does not state it. It informs titles and trips; it is not
a location record or a map pin. Domain: `backend/app/domains/finance/`.
_Avoid_: Location, address, trip.

**Trip**:
A run of at least two days (or a hotel night) of spending away from the home city,
derived from places and shown as a Tag named `<city>-trip` (`vizag-trip`) on the
rows inside it. The home city is the owner's setting, else where most of the last
90 days' expenses happened. A trip is recomputed as rows arrive and never
overrides a row the owner edited or a trip tag they removed. Domain:
`backend/app/domains/finance/trips.py`.
_Avoid_: Trip record, itinerary, journey.

**Payee rule**:
What the owner taught Jarvis about one payee: a normalised payee key ("swiggy",
matching "RAZ*Swiggy Bangalore" and "swiggy@okhdfc" alike) mapped to an optional
Head, type, Tags and title. It is created from a correction ("always for this
payee"), applied to new capture before any AI guess and re-applied once (with
undo) to past rows from that payee, and never overwrites a row the owner edited.
Deleting a rule never touches past rows. Domain: `backend/app/domains/finance/` (`normalize.payee_match_key`).
_Avoid_: Filter, mail rule, category rule, automation.

**Receipt enrichment**:
A merchant receipt (Swiggy, Zepto, Agoda, Uber, Amazon) improving the bank or card debit it paid. It
counts only when its sender is a DKIM-verified merchant and its order total is proven in the body; it
matches by exact amount, order date within -1/+2 days and merchant similarity. The debit gets the
receipt's title and items, a Head, Tags and place when it has none, and the receipt as evidence, unless
the owner edited the row. A receipt never books a transaction on its own: unmatched receipts wait (7
days) for their debit. Domain: `backend/app/domains/finance/capture/receipts.py`.
_Avoid_: Receipt import, order booking, second expense, merge (that is dedupe of
two alerts of one payment).

**Verified alert**:
A bank, card or UPI email whose money facts code has proven: the amount (and any
available balance) is stated in the body as the same paise value the model read
and is the figure a transaction verb points at ("debited", "spent", "for ₹…"),
and Gmail's DKIM check says an allowlisted bank signed it. Only a verified alert
can become a ledger row; it books as posted when its account is confirmed and its
type and payee are clear, and otherwise asks one question in the feed. The model reads an
email; it never makes one verified. Domain: `backend/app/domains/finance/capture/`
(`verify.assess`).
_Avoid_: Trusted email, AI-booked, parsed SMS, the From header (never trusted).

**Card name**:
What a credit card is called in Money, Bills due and the Pane ("HDFC Regalia Gold
••9649"). A card starts on its bank's default name ("HDFC Bank Credit Card"); the
newest of its own mail that names the product renames it ("Your HDFC Bank - Regalia
Gold Credit Card Statement" → "HDFC Regalia Gold"). A live, confirmed card no mail
names is asked about once in the bell ("What do you call HDFC Bank Credit Card
••6148?"), answered in place. The owner can rename any account in Money or by telling
the Assistant; a name the owner chose is never overwritten by mail. Domain:
`backend/app/domains/finance/card_names.py`.
_Avoid_: Card label, nickname, product name (the bank's word for it).

**Discovered account**:
A bank account or card Jarvis created from a verified alert's institution and
last-4 digits, named after the bank ("HDFC Bank", "HDFC Bank Credit Card") with
the digits stored separately. When the alert itself says the digits are the
owner's ("debited from your A/c XX9556", "your … Credit Card ending 9649") code
confirms it at once. Otherwise it stays discovered until the owner confirms or
renames it, and its rows wait for one question per account ("Is HDFC Bank ••2210
yours?"); "Yes, mine" confirms it and posts them. An account that is not the
owner's is archived in Money settings, which takes its captured rows out of the
totals (undoable); an archived account is never re-discovered.
Domain: `backend/app/domains/finance/capture/accounts.py`.
_Avoid_: Auto account, detected card, linked account.

**Money question**:
A question a ledger row asks because code could not settle it — its own
`review_question` ("₹3,883 at HP — fuel or travel?"), or one question for every
row waiting on a Discovered account ("Is HDFC Bank ••2210 yours?"). Derived from
the ledger, never stored on its own; a few wait in the bell as `finance_review`
items, the rest on Money's "Needs a look". Opening one, from either place, is a
Conversation where the owner taps an answer or says it in words; it goes away by
whatever path answers, removes or re-keys its rows. Domain:
`backend/app/domains/finance/review_queue.py` (bell mirror: `review_bell.py`).
_Avoid_: Review item, alert, task (it is not a to-do), notification.

**Pre-triage**:
The deterministic step that settles an email before any model call when code
already knows the answer: a sender on no allowlist, an OTP, a statement notice, a
marketing sender with no transaction in it, or mail with no money figure. It
never books; it only spares the model. Domain:
`backend/app/domains/finance/capture/triage.py`.
_Avoid_: Spam filter, Gmail filter, label rule.

**Bill**:
A known upcoming outgoing the owner declares (a subscription, EMI, insurance or a
card's annual fee), one-off, monthly or yearly, so Available can set it aside
before it is charged. A Bill can exist for tracking only: it reserves money only
inside the payday window and only until its current cycle has an attached payment
(an Expense whose payee matches the Bill's payee key, derived, never linked by
hand). A Bill is not an Expense until it posts, and rent can instead ride a
recurring task's Planned cost. Money settings suggests Bills from the Recurring
detector. A **card bill** is a Bill on a credit card that nobody declares: it is
derived on read, the read statement's total due on its due date, or before the
cycle closes the card's spends minus refunds since the last close ("so far"). It
stops counting once a payment covers it or its due date passes, like any Bill.
Domain: `backend/app/domains/finance/`.
_Avoid_: Commitment (that is a goal-linked recurring task), recurring task,
budget, expense.

**Value link**:
The record that an Expense saved or earned the owner money thanks to one of their
Bills ("this saved ₹300 with the Pantaloons card"): a kind (saved or earned), an
amount and a date. Only the owner's manual links are stored, one per Expense; the
value a Benefit rule or a card's cashback derives is computed on read and never
stored, and a manual link for an Expense replaces any derived value for the same
Bill. A Bill's value ledger for its current cycle is paid, got back (saved plus
earned), net and last used.
Domain: `backend/app/domains/finance/`.
_Avoid_: Reward, discount (a value link is the record, not the offer), receivable.

**Benefit rule**:
What a Bill gives back, kept on the Bill: for example "10% off at Pantaloons". It
derives a saving on every matching posted Expense in the cycle
(saved = amount / (1 − rate) − amount) without the owner linking anything; a refund
of such a purchase takes the saving back.
Domain: `backend/app/domains/finance/`.
_Avoid_: Offer, coupon, reward rate (there is no points or reward-rate model).

**Renewal prompt**:
The "Worth renewing?" question a Bill asks once before it renews: yearly Bills and
card annual fees always, a monthly Bill at most once a quarter and only when its
value looks doubtful (got back below paid, nothing used this cycle after at least
one cycle of payments, or a price rise). It is an owner-declared reminder, not coach
contact: the Bill's `renewal_prompt` setting is the consent, so it is delivered
through the notifications schedule and the bell, never prepended to a chat reply.
The answers are Keep, Cancel (stops the Bill, and the owner cancels with the
provider), Not now (until the next cycle) and Don't raise again (sets the Bill's
`renewal_prompt` to never). Domain: `backend/app/domains/finance/`.
_Avoid_: Renewal alert, subscription review.

**Available**:
The single money answer: Money on hand minus the Bills due before the next payday
(declared Bills and card bills, by due date), dated planned task costs and the
owner's buffer, for the window from today to the next payday. It is always shown
itemised and may be negative. Its second answer, **after salary**, adds the
Salary and sets aside the Bills due in the following payday window; it is the only
place expected money is added. Money coming back is never added. Available is
computed from account balances and obligations, not from the ledger history, so
an Expense moves spending, trends and Actual cost but not Available until the
account balance is updated (a card spend moves its card bill). Domain:
`backend/app/domains/finance/`.
_Avoid_: Balance, safe to spend, left to spend, commitment, disposable income.

**Salary**:
The monthly take-home pay "after salary" adds on payday. HDFC sends no mail for
it, so Jarvis learns it from the bank balance notices: the rise around payday that
no booked row explains. The owner corrects it by telling the Assistant; a later
payday's rise replaces that. It is never a ledger row. Domain:
`backend/app/domains/finance/salary.py`.
_Avoid_: Income (a Came in row), expected income, paycheck.

**Planned cost / Actual cost**:
A task's money pair: Planned cost is the finance-owned amount set on the task
(dated open plans are set aside in Available), and Actual cost is derived from
the Expenses linked to that task, summed at My share — never stored as a second
number. The task shows the two with their variance; the tasks domain carries no
money columns. Domain: `backend/app/domains/finance/`.
_Avoid_: Estimate, budget, commitment, task expense.

