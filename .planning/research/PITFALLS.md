## Pitfalls Research — v2.0a Daily Planner (Planning Layer)

**Domain:** Daily-planner / scheduling-AI built on top of an existing tasks domain, with first-OAuth-in-project (Google Calendar read-only), Telegram free-form replan, and AI day-planning suggestions
**Researched:** 2026-05-21
**Confidence:** HIGH on Google Calendar API and OAuth specifics (verified against Google docs); MEDIUM on AI-scheduling failure modes (general patterns + Jarvis-specific reasoning); HIGH on Jarvis-internal pitfalls (grounded in this codebase's known patterns and prior wellbeing-v1.5 lessons)

> Pitfall framing for v2.0a: this milestone is the first time Jarvis owns a *plan* (not just a list of tasks), the first OAuth integration, the first time AI prescribes a *schedule* rather than extracts a record, and a major UI surface (the planner page) appears in a project where most pages are read-views over already-extracted data. Each section below is grouped by the failure mode most likely to bite, ordered by severity within group.

---

## Critical Pitfalls

### Pitfall 1: Storing Google Calendar refresh tokens that silently die

**What goes wrong:**
You ship the GCal connect flow, it works in dev for two days, then on day 8 every user's calendar reads start failing with `invalid_grant`. You log a generic 500. The planner page silently shows "no events" — looking exactly like a working integration with an empty calendar. User trusts the empty schedule, plans on top of meetings they actually have.

**Why it happens (Jarvis-specific):**
1. **7-day testing-mode trap:** OAuth consent screens in "Testing" publishing status with non-basic scopes (and `https://www.googleapis.com/auth/calendar.readonly` is non-basic) issue refresh tokens that **expire after 7 days** (verified — see Google's [OAuth 2.0 docs](https://developers.google.com/identity/protocols/oauth2)). Single-user self-hosted Jarvis means the user never bothers to "Publish" the app — the testing app is *the* app forever.
2. **6-month idle revocation:** Refresh tokens unused for 6 months get revoked. A user who connects GCal but doesn't open Jarvis for a vacation breaks silently.
3. **Password change revocation** happens silently with Gmail-adjacent scopes.
4. The `wellbeing` domain pairing-code pattern *doesn't apply here* — pairing codes are stable secrets; OAuth tokens are not. Reusing the wellbeing mental model will lead to "why does my pairing keep breaking?" framing that misdiagnoses the issue.

**How to avoid:**
- **Move OAuth consent screen out of "Testing" before user-facing release.** "In production" status (even unverified) does *not* impose the 7-day refresh-token expiry for non-sensitive scopes. Document this in the deployment runbook.
- **Treat `invalid_grant` as a domain event, not an HTTP error.** When token refresh fails, set `gcal_connections.status = 'reauth_required'`, surface a banner on /today and the planner page ("Reconnect Google Calendar — your authorization expired"), and **fail loudly in the planner UI with an empty-state that says "Calendar disconnected" not "No events today."**
- **Add a daily background job** (uses Phase 3.5 APScheduler) that pings GCal `events.list` per connected user with `maxResults=1` to detect token death within 24h instead of waiting for the user's next plan-my-day request.
- **Never trust a successful 200 with an empty `items[]`.** Distinguish "user has no events today" from "API key works but token doesn't" — the latter returns 401, the former returns 200 with empty items. Code defensively.
- **Persist a `gcal_token_minted_at` timestamp** so we know token age at debug time.

**Warning signs:**
- Logs show `google.auth.exceptions.RefreshError` or HTTP 401 from googleapis.com
- Planner consistently shows fewer events than the user's actual calendar
- Users say "Jarvis stopped seeing my meetings" — investigate before assuming it's a UI bug

**Phase to address:** GCal OAuth phase (early in v2.0a). The reconnect-required UI state is a **Phase 1 gating requirement**, not polish.

**Severity:** **Project-killer** — silently-empty calendar leads to over-scheduling on top of real meetings, which destroys trust in the planner itself, which is the entire milestone.

---

### Pitfall 2: Timezone bugs from Jarvis having no `user.timezone` field

**What goes wrong:**
The wellbeing v1 design used UTC throughout — a defensible decision when "today" is just a label on rollups. The planner can't get away with this. A 9am meeting from GCal arrives as `2026-05-21T13:00:00Z`. Jarvis stores it as 13:00 UTC. The planner UI shows the user a 1pm block that's actually their 9am meeting. User schedules deep work at "10am" (Jarvis time), arrives at 6am their time, blames Jarvis.

The DST transition cases are worse: a recurring 8am meeting that becomes 7am for two weeks of the year unless the iCal RRULE is interpreted in the originating timezone, not UTC.

**Why it happens (Jarvis-specific):**
- **There is no `users.timezone` column today.** Adding one is mechanically simple; getting *every* read-path to use it correctly is not. Wellbeing rollups, weekly summaries, today narration, slot logic, GCal events — they each need to agree on what "today" means.
- GCal API returns events in the *event's* originating timezone, not the *calendar's* default timezone, *unless* you pass `timeZone` parameter. Mixing these without a single source of truth produces silent wrong answers.
- All-day events use `date` (no time) while timed events use `dateTime` — code that does `event.start.dateTime` blindly crashes on birthdays/holidays/all-day OOO blocks.
- DST transitions: in 2026, US DST starts March 8 and ends Nov 1. A planner that does naive `datetime + timedelta(hours=1)` math during a DST window can show a non-existent 2:30am slot or a duplicated 1:30am slot.

**How to avoid:**
- **Add `users.timezone` (IANA name like `America/Los_Angeles`) in the FIRST phase of v2.0a, before any planner code lands.** Default to `UTC` for migration safety, but force the user to set it on first planner-page visit (modal: "What timezone are you scheduling in?").
- **Establish a single canonical "today" function** at `app/core/time.py` that takes `user_id` and returns `(today_start_utc, today_end_utc, tz_name)`. Use it everywhere. No more `datetime.utcnow().date()` in planner-adjacent code.
- **Store all timestamps in UTC, render in user TZ.** Never store local times. This is non-negotiable for anything that crosses a DST boundary.
- **For recurring events, do NOT expand the RRULE locally** — call GCal's `events.list` with a `timeMin`/`timeMax` window and let Google return *expanded instances*. RRULE expansion is hard; offload it.
- **Audit wellbeing rollups** — when timezone arrives, wellbeing's "UTC is fine" assumption needs explicit re-validation. The `wellbeing.summary()` boundary makes this surgical, but it must happen.

**Warning signs:**
- Any test that uses `datetime.utcnow()` instead of an injected clock
- Manual RRULE parsing code anywhere (RRULE expansion code is a smell unless the dev is a calendar specialist)
- Planner showing event times that are off by N hours where N is some round number
- Tests that pass in March or November but fail at solstice (or vice versa)

**Phase to address:** Phase 1 of v2.0a (foundations) — `users.timezone` column + canonical `today()` helper must land before any planner UI or GCal read code.

**Severity:** **Project-killer** — wrong-time meetings make the planner actively harmful.

---

### Pitfall 3: AI day-planner hallucinates time slots that violate the user's actual calendar

**What goes wrong:**
User asks Jarvis "plan my day." Jarvis sees 3 GCal events and 5 unscheduled tasks. The LLM, prompted with "schedule these tasks honoring the user's calendar," confidently returns a JSON plan that schedules a 90-minute deep-work block at 2pm — directly on top of the user's 2pm-3pm meeting. User accepts the plan. Misses the meeting.

This is the central reliability problem of AI-as-scheduler: LLMs do not respect hard constraints reliably, no matter how forcefully you prompt. Even GPT-4-class models routinely mis-add `start + duration` and produce overlapping blocks when given >5 events.

**Why it happens (general + Jarvis-specific):**
- LLMs treat constraints as *suggestions*. "Don't overlap meetings" in the prompt is not a guarantee; it's a probability bump. With 5+ events the failure rate is non-trivial.
- LiteLLM's structured-output mode validates *shape* (it's a valid JSON `Plan` object) but not *semantics* (the plan obeys constraints).
- Jarvis's existing extraction-engine pattern (LLM → pending_review → user confirms) doesn't translate directly. There, the LLM proposes a *fact* the user can sanity-check ("you ate 3 eggs"). Here, the LLM proposes a *plan* that's hard to sanity-check at a glance — overlap with a 2pm meeting requires the user to remember they have a 2pm meeting.

**How to avoid:**
- **Constraint-checker post-pass — non-negotiable.** After the LLM returns a proposed plan, run a deterministic Python validator that:
  1. Asserts no proposed block overlaps any GCal event for that day
  2. Asserts no two proposed blocks overlap each other
  3. Asserts every block fits within day boundaries (post-wake, pre-sleep)
  4. Asserts every block honors hard Guidelines (e.g. "no meetings before 10am")
  If validation fails, **reject and re-prompt the LLM with the violation**, up to N=2 retries. After N retries, surface a "Jarvis couldn't produce a clean plan — here are the conflicts" UI.
- **Treat the LLM's job as *ordering and rough sizing*, not exact slotting.** Have it output `[{task_id, suggested_window: "morning", duration_minutes: 90}, ...]` and let a deterministic scheduler place them in actual slots. This dramatically reduces the constraint-violation surface area. *The LLM proposes; Python disposes.*
- **Limit input scale.** Pass at most 10 unscheduled tasks + at most 15 GCal events to the LLM. Truncate with priority-based filtering. Quality drops sharply past this.
- **Render the proposed plan diff-style** ("New: 90m deep work at 11am. Already scheduled: standup at 9am.") so the user sees both old and new state side-by-side before confirming. Mirrors the wellbeing v1.5 confirmation pattern.

**Warning signs:**
- Any production code path that commits a plan to DB before the deterministic validator runs
- LLM prompt files that say "you must not overlap" without a structural guarantee behind it
- Test suite missing cases like "LLM returns overlap, validator catches, re-prompt fires"

**Phase to address:** Daily Planner core phase (mid-v2.0a). The validator is a **scope-defining** component — without it, the planner is unsafe.

**Severity:** **Project-killer** — one missed meeting is enough to lose user trust forever, and unlike a wrong calorie count there's no "save your correction" recovery.

---

### Pitfall 4: Treating cancelled/deleted GCal events as "still on the calendar"

**What goes wrong:**
User cancels their 3pm meeting in Google Calendar. Jarvis cached the event yesterday. Today's planner sees the cached event as a constraint and refuses to schedule deep work at 3pm. The user, who *can* now do deep work at 3pm, gets a worse plan than if Jarvis had no calendar integration at all.

**Why it happens:**
- GCal's incremental sync API (`syncToken`) returns "cancellation stubs" — events with `status: "cancelled"` and minimal other fields. Code that filters `if event.summary` or `if event.start` will silently drop these stubs and never apply the deletion to the local cache.
- Full-list `events.list` calls (without syncToken) by default exclude cancelled events — making it look like sync works in dev (where you full-list each time) and break in prod (where you incremental-sync to save quota).
- Recurring event exception handling: an `exception` to a recurring event (a single-instance edit or cancellation) arrives as a separate event with `recurringEventId` pointing at the parent and `originalStartTime` pointing at the affected instance. Code that ignores `recurringEventId` will see the exception as a stray duplicate event.

**How to avoid:**
- **If we cache GCal events at all, use `syncToken`-based incremental sync, and explicitly handle `status === "cancelled"` as "delete from local cache."** Document this in the GCal service module header.
- **Better: don't cache. Read-through on every plan request.** Jarvis is single-user, traffic is tiny — quota isn't a problem at the v2.0a planner usage rate (single-digit reads/day). The `events.list` quota is generous (1M reads/day shared across the Calendar API). Read fresh, avoid the staleness class of bugs entirely.
- **If caching is added later, add a "freshness window" — events older than 5 minutes from cache must trigger a refresh.** Plus a 60-second TTL within a single planner-page render to avoid hammering the API on a refresh-loop bug.

**Warning signs:**
- Code path that reads from a `gcal_events_cache` table without checking `last_synced_at`
- No test case for "event cancelled in GCal, planner re-runs, slot frees up"
- Logs mentioning `recurringEventId` only as a debug aside, never as a routing key

**Phase to address:** GCal integration phase. **Decision early:** read-through vs. cache. Lean read-through unless and until a quota or perf problem appears.

**Severity:** **Costly-rework** — caches are notoriously hard to retrofit correctness onto. Get the model right first.

---

### Pitfall 5: Telegram free-form planner action conflicts with the existing reply-to-task fast path

**What goes wrong:**
The user replies to yesterday's "morning yoga" Telegram message with "move it to tomorrow." Today, the wellbeing-v1.5-era reply-to-task fast path classifies this as `task_action: defer` against the *original yoga task* — treating it as completing/deferring that specific task. But the user actually meant "move my 9am yoga slot to tomorrow's plan" — a *planner* operation, not a task operation.

Now imagine the inverse: user sends a free-form message "snooze my 3pm slot to 5pm." The planner extractor handles it. But there's no 3pm slot on today's plan — the user actually has a 3pm GCal *meeting* and meant something else entirely. The system picks the wrong handler, applies a no-op silently, user thinks the snooze worked.

**Why it happens (Jarvis-specific):**
- Two extractors now compete: existing `inbound_reply.py` (reply-to-task) and existing `inbound_disambiguation.py` (free-form `task_action`). Adding a third — planner-action extractor for "move/snooze/cancel slot" — multiplies the routing surface.
- The free-form extractor uses an LLM classifier; ambiguous text goes to whichever extractor's prompt happens to win. There is no unified router that says "is this about a *task* or a *plan*?" first.
- "Move my 3pm" is genuinely ambiguous: it could mean a task scheduled at 3pm, a slot at 3pm, or a GCal event at 3pm (which we can't move — read-only).

**How to avoid:**
- **Add an explicit "planner-action vs task-action vs new-capture" triage step before extractor fan-out.** Mirrors the existing `extraction.py` triage pattern. Triage classifies the intent; the planner-action extractor only runs if triage says so.
- **Make ambiguity surface as an inline-keyboard disambiguation,** *not* a silent best-guess commit. Reuse the existing inline-keyboard pattern from `inbound_disambiguation.py`. Buttons: "Move slot 3pm→5pm" / "Defer task X" / "Something else."
- **Hard-code the read-only constraint into the planner extractor prompt:** "If the user references a GCal event, refuse and explain Jarvis can't write to Google Calendar yet."
- **Always log the intent classification** to `ai_audit_logs` with the candidate intents and confidence scores. When users complain "Jarvis did the wrong thing," you can replay the classification.
- **Test the cross-extractor cases explicitly:** reply-to-task containing slot-language ("move it to 5pm"); free-form text resembling a task action ("complete my morning yoga slot").

**Warning signs:**
- Two extractors both claim to handle the same message (look in audit logs for duplicate `ai_audit_logs` entries)
- User-reported "I told Jarvis X and it did Y" issues that turn out to be intent misrouting
- Test suite has separate test files for each extractor but no integration test exercising the router

**Phase to address:** Telegram day-replan phase (later in v2.0a). Triage layer must land *before* the planner-action extractor goes live in main.

**Severity:** **Costly-rework** — extractor untangling is painful; cleaner to do triage right the first time.

---

### Pitfall 6: Cold-start planner page that's empty and uninviting

**What goes wrong:**
First-day user opens `/planner`. They haven't connected GCal. They have 3 unscheduled tasks. The page renders: blank time grid, "0 events," "0 scheduled blocks." Nothing to do. No CTA. They close the tab. Never come back to the planner.

**Why it happens:**
- Planner is the largest *new* UI surface in the project and a default-empty page is the worst possible introduction. Today/Journal/Progress/Tasks all have content for a brand-new user (narration, goal cards, etc.). Planner doesn't.
- Triple cold-start: (a) no GCal connected → no constraints, (b) no unscheduled tasks → nothing to plan, (c) no Guidelines defined → AI has no opinions.
- Designers tend to design the "happy path" mockup (full day, real events, real blocks) and forget the empty state.

**How to avoid:**
- **Three explicit empty states**, each with a single primary CTA:
  1. **No GCal:** Big "Connect Google Calendar" card with a 1-line "why" ("So Jarvis can plan around your meetings"). Skip option goes to state 2.
  2. **No tasks:** "Add a task to plan your day around" with inline task quick-add (don't bounce to /tasks).
  3. **No Guidelines:** Soft prompt "Tell Jarvis your time budgets" with a one-question example ("How many hours of focus work per day?"). Optional, not blocking.
- **Default-show today even if empty.** Render a 7am–9pm time grid with the current time indicator and a "Plan my day" CTA at the top — *that* is the page's hero state, not a sad blank.
- **Use Paper MCP to mock empty states FIRST**, full state second. (Existing pattern: design the mockup before the component. Reinforce: design the empty state mockup before the component.)
- **The GCal connect flow itself must not be a brick wall.** "Skip for now" is a first-class option. Re-prompt softly later (e.g., once a week as a banner) rather than gating planner usage on it.

**Warning signs:**
- The /planner mockup in Paper has only one screen ("everything full")
- Manual QA bug: "I logged in and the planner page made no sense"
- No test case exercising "user with 0 GCal events, 0 tasks, 0 Guidelines opens /planner"

**Phase to address:** Planner UI phase. Empty-state design is a Phase deliverable, not a TODO for "later."

**Severity:** **Costly-rework** — first impressions for a flagship feature directly determine adoption. Empty state is half the design work, not a polish step.

---

### Pitfall 7: Migration breaks existing un-scheduled tasks

**What goes wrong:**
v2.0a extends the `tasks` table with `start_time` and `duration_minutes`. The migration adds them as nullable. All 200+ existing tasks have `NULL` for both. The new planner queries `WHERE start_time IS NOT NULL`, hides them. The old tasks page queries `WHERE start_time IS NULL`, shows them but now thinks every task is "unscheduled" — including tasks that have a `due_date` and were always expected to be done that day.

Conversely: the new code defaults `start_time` to *something* during creation, every old client (Telegram bot creating a task, journal extraction creating a task) starts producing scheduled tasks, and they all collide at "right now."

**Why it happens:**
- Schema additions to a foundational domain (tasks) ripple through every consumer — extraction, Telegram, suggestions, weekly summary, widgets, frontend list views.
- "Nullable column" looks like a safe migration, but the *meaning* of `NULL` (unscheduled? legacy? deferred?) isn't captured in the schema.
- The existing `tasks/actions.py:apply_task_action` has a `schedule` action — it likely already updates a `scheduled_for` field or similar; v2.0a may need to *replace* that semantic, not add alongside it.

**How to avoid:**
- **Audit `tasks/actions.py` and the existing schedule action FIRST.** Before adding `start_time`, understand what's already there. Is `due_date` the schedule field? Is there a `scheduled_for`? Reuse where possible; rename for clarity if a fork is unavoidable.
- **Distinguish three task states explicitly:** `unscheduled` (no plan yet), `due_only` (has a date but no time block — legacy + casual), `time_blocked` (planner-scheduled with start_time + duration). Encode this with a state column or a clear `coalesce()` discipline, not via NULL semantics.
- **Backfill migration:** for existing tasks with a `due_date`, leave `start_time` NULL but document that the planner treats them as "needs slotting." Don't auto-assign times; let the user re-plan.
- **Each cross-domain consumer updated in the same PR as the schema change.** Telegram inbound, extraction, suggestions, widgets — none should read tasks via raw SQL; they all go through `tasks/service.py`. Make that the choke point.
- **Add a feature flag** (env var `PLANNER_ENABLED=false` for rollback) so we can ship the schema migration safely and then turn the planner UI on once everything else is verified.

**Warning signs:**
- A PR that touches `tasks/models.py` but not `tasks/service.py`'s read functions
- Frontend code reading `task.start_time` directly without a fallback
- "Tasks vanished" reports from the user after deploy

**Phase to address:** Phase 1 of v2.0a (the Tasks-domain extension). Pre-condition for any planner work.

**Severity:** **Costly-rework** — task data is precious; corrupting it is high-blast-radius. But not project-killer if caught early via the audit.

---

## Moderate Pitfalls

### Pitfall 8: Guidelines as rigid constraints without a "soft-mode" outlet

**What goes wrong:**
User declares "no meetings before 10am." A 7am dentist appointment shows up on GCal. The planner now refuses to plan anything — or worse, plans a deep-work block over the dentist appointment because the constraint says "no meetings, so don't honor that block."

**Why it happens:**
- Real life violates rules. Guidelines designed as hard caps fail every time reality intrudes.
- AI prompts are bad at "soft" — they're either "do not violate" (rigid) or "consider" (ignored).

**How to avoid:**
- **Default Guidelines to soft (target with slack), with an explicit "hard" toggle per Guideline.** UI shows: "4h focus work/day [target / cap]". Most users pick target; some specific rules ("no meetings before 10am") can be hard.
- **Soft mode in AI prompt:** "User prefers no meetings before 10am. If a meeting appears anyway, schedule around it without complaint." Hard mode: "User refuses meetings before 10am. If GCal shows one, flag it as a violation in your output, do not work around it silently."
- **Surface adherence as an end-of-day metric**, not a real-time block. Weekly summary tells the user "you held 4h focus 3 of 5 weekdays" — adherence as feedback, not enforcement.

**Warning signs:** First Guidelines bug report is "Jarvis won't plan my day because of a 7am dentist visit"

**Phase to address:** Guidelines phase. Soft/hard distinction is in the data model from day 1, not a v2 retrofit.

**Severity:** Costly-rework — the data model decision (`is_hard: bool`) is cheap to add now, expensive to add after the table has data.

---

### Pitfall 9: Per-week vs. per-day Guideline budgets create double-counting bugs

**What goes wrong:**
"4h focus/day" is also "20h focus/week." Jarvis tracks both. A day where the user does 6h focus contributes 6h to the week — but the day-level rule says "exceeded by 2h." The reporting says "violated daily, exceeded weekly target by 2h." User: "Wait, did I do well or not?"

**Why it happens:**
- Daily and weekly views of the same data give contradictory verdicts under threshold-style accounting.
- Cold-start: in week 1 there's no historical week-level pattern to baseline against.

**How to avoid:**
- **Pick one primary unit per Guideline at creation time** ("daily" or "weekly"), with the other view as a derived rollup that is *informational, not a separate verdict*.
- **Rolling 7-day window**, not calendar week, for weekly Guidelines — avoids the "Sunday reset wipes out a great week" cliff.
- **Cold-start: don't compute adherence until the Guideline has been active for one full unit period.** A new daily Guideline shows "first day — gathering data" until tomorrow.

**Phase to address:** Guidelines phase. **Severity:** Nuisance.

---

### Pitfall 10: Recurring tasks aren't a thing in v2.0a but the planner makes the user want them

**What goes wrong:**
Once users plan a day, they think "I do this every Monday." Two weeks in: feature requests pile up for recurring tasks. The data model wasn't designed for them. Retrofitting recurrence onto `tasks` becomes a bigger lift than v2.0a originally was.

**Why it happens:** Schedulers naturally invite recurrence; users don't differentiate "every Monday" from "this Monday."

**How to avoid:**
- **Explicitly defer recurrence to v2.1+ in REQUIREMENTS.md.** Document the deferral; don't quietly leave it ambiguous.
- **Read-only GCal recurrence is *enough* for the v2.0a UX:** users put recurring meetings in GCal, Jarvis reads them. Tasks themselves stay one-off in v2.0a.
- **Plan the data model for future recurrence** — leave room for a `recurrence_rule` column without committing to it. (Adding a nullable RRULE column later is cheap; restructuring task identity around series-vs-instance is not.)

**Phase to address:** Planning sessions before v2.0a starts (deferral is a scoping decision). **Severity:** Nuisance now, costly-rework if deferred without an exit.

---

### Pitfall 11: Service-worker / background-scheduling for slot notifications (deferred to v2.0b)

**What goes wrong:**
Phase 3.5 lists this as an open question; v2.0a defers it but the boundary is fuzzy. If the planner UI in v2.0a does *anything* with notifications (even a "preview" toast), it'll set a precedent we don't want and force the SW question into v2.0a accidentally.

**How to avoid:**
- **Hard rule: v2.0a planner UI displays scheduled slots but emits no notifications and registers no service worker.** SW is a v2.0b problem.
- **The "slot" concept lands in v2.0a (data model, UI)** but the *event-firing* lifecycle is v2.0b territory.

**Phase to address:** Scoping pre-v2.0a kickoff. **Severity:** Nuisance.

---

### Pitfall 12: AI suggests "plan my day" via the suggestion bell — colliding with existing extraction-driven suggestions

**What goes wrong:**
Existing suggestions are *facts to confirm* ("you walked 3 miles — log it?"). A "plan my day" suggestion is fundamentally different — it's an *action proposal* with an entire schedule attached. Stuffing it into the same `suggestions` table with the same materializer pattern leads to:
- The bell dropdown trying to render a 90-minute schedule in a 200px-wide card
- Approve-suggestion materializer trying to produce a single domain record from what's actually a multi-row plan
- Users confused about why one bell item mutates 5 things at once

**How to avoid:**
- **Treat day-plan suggestions as a distinct surface.** They live on the planner page, not in the bell. The bell can have a "Jarvis suggests planning your day — open planner?" *link*, but the actual proposed plan renders on the planner.
- **The "suggestion" data model for plans needs its own table** (`plan_proposals` or similar) — schedule-shaped, not record-shaped.
- **Approval cascade is multi-row;** the existing materializer pattern is single-row. Don't force-fit.

**Phase to address:** AI day-planning suggestions phase. **Severity:** Costly-rework if forced into the bell pattern.

---

## Minor Pitfalls

### Pitfall 13: Planner page rendering 24h × 60min grid causes layout jank

The naive implementation uses 1440 div rows. Use a grid with overlap math computed in JS, render only the active hours (e.g., 6am–11pm), use absolute positioning for blocks. Severity: nuisance. Phase: Planner UI.

### Pitfall 14: Date strip / date picker timezone mismatch with planner

Existing date strip on /journal uses local-browser dates. The planner needs server-aware dates. Reusing the date strip without verifying it produces the user's-timezone date is a small but real footgun. Severity: nuisance. Phase: Planner UI.

### Pitfall 15: GCal scope creep — asking for too much during OAuth

Default to `https://www.googleapis.com/auth/calendar.readonly` (or even `calendar.events.readonly` if it's enough — verify). Don't ask for `calendar` (write) "in case we need it later." Each extra scope expands the consent screen and slows verification when we eventually publish. Severity: nuisance now, costly-rework if shipped wrong. Phase: GCal OAuth.

### Pitfall 16: GCal API quota assumed unlimited

Quota is generous (1M req/day shared across the Calendar API per project) — but at multi-user scale or with a chatty refresh-on-every-page-load, hitting it is plausible. Add a per-user 60-second event-list cache to absorb refresh-loop bugs without thinking about quota. Severity: nuisance. Phase: GCal integration.

### Pitfall 17: RailWidget cache invalidation already known broken — planner widget will inherit it

Project context flags this: `RailWidget` self-fetches via `useEffect+getWidgetData`, NOT React Query — so cache invalidation doesn't propagate. If v2.0a adds a "Today's Plan" rail widget, it'll have stale data after a re-plan. Either fix the rail-widget data path (out of v2.0a scope) or document the staleness and add a manual refresh affordance. Severity: nuisance. Phase: rail-widget integration phase.

### Pitfall 18: Telegram outbound mirror floods user with replan confirmations

Existing pattern: bell notifications mirror to Telegram. If the planner produces a "plan-ready, confirm?" notification per re-plan, the user gets pinged on every refresh. Rate-limit replan confirmations (max 1 per 30 min) and don't mirror low-confidence replans. Severity: nuisance. Phase: Telegram day-replan.

---

## Technical Debt Patterns

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Read GCal events on every page render (no cache) | No staleness bugs; simplest possible code | API quota exposure if traffic grows; UI latency added per render | **Acceptable for v2.0a** — single-user traffic, generous quota. Revisit only if quota or perceived latency becomes a problem |
| Store GCal events in `events` table generic-JSON style | Reuses existing infra | Loses GCal-specific fields, no syncToken support, harder to handle exceptions | Never — make a `gcal_events` cache table if caching is needed |
| Default `users.timezone` to UTC and skip the prompt | Ships faster | Every user is silently broken until they happen to notice | Never for the planner — force timezone prompt on first planner-page visit |
| Single LLM prompt that "plans the day" without a validator post-pass | Fewer moving parts | Hallucinated overlaps reach production | Never — validator is non-negotiable |
| Planner page that 404s if GCal not connected | Simpler logic | Forces every user through OAuth before they can use the planner; cuts adoption | Never — empty states are mandatory |
| Hard-deleting a slot when a user cancels it (vs. soft-delete with reason) | Simpler schema | Loses signal that Phase 4 snooze-mining will need | **Never** — all slot cancels store a reason and are soft-deleted |
| No feature flag for the planner UI | Less infra | Can't roll back without revert | Acceptable only if migrations are fully reversible — but a `PLANNER_ENABLED` flag is 5 lines, just add it |

---

## Integration Gotchas

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| Google Calendar OAuth | Using the OAuth library's default refresh handling without surfacing `invalid_grant` to a user-visible state | Persist `gcal_connections.status`; flip to `reauth_required` on any refresh failure; banner the user |
| Google Calendar OAuth | Asking for `https://www.googleapis.com/auth/calendar` (full scope) "for future write access" | Use `calendar.readonly` (or `calendar.events.readonly` if it covers our needs) — fewest scopes wins on consent UX and verification |
| Google Calendar OAuth | Leaving the consent screen in "Testing" mode forever | Move to "In production" (unverified is fine for self-host) before user-facing release; document this in the deploy runbook |
| Google Calendar API | Filtering on `if event.summary` to find "real" events | Use `event.status` to detect cancellations; check `event.start.date` vs `event.start.dateTime` to handle all-day vs timed events |
| Google Calendar API | Calling `events.list` without `singleEvents=true&orderBy=startTime` for a date window | Always pass `singleEvents=true` for recurring expansion; let Google do the RRULE work |
| Google Calendar API | Storing event timestamps in user-local time | Always UTC in DB; render in user TZ; store the `event.start.timeZone` field separately for round-trip correctness |
| LiteLLM (existing) | Calling `litellm.completion` directly from new planner code | Always go through `app/ai/llm.py` `LiteLLMClient` (project rule, not a suggestion) |
| Telegram extraction (existing) | Adding the planner-action extractor as a fourth peer extractor | Add a triage layer first that routes to *one* of: planner-action, task-action, new-capture |
| SQLAlchemy migrations | Adding `start_time` to `tasks` with a non-null default of "now" | Always nullable on add; backfill explicitly per use-case (here: leave NULL, let user re-plan) |
| `wellbeing.summary()` boundary | Reading wellbeing data directly in planner code (e.g., to pace energy) | Always go through the boundary function — preserves the future-extraction contract documented in PROJECT.md |

---

## Performance Traps

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| Re-rendering 1440-row time grid on every event change | Page jank, scroll lag | Render only active hours (6am–11pm); use absolute-positioned blocks not row-per-minute | Single-user OK at small block counts; janky already at >20 blocks |
| Computing overlap math per-block per-render | O(n²) overlaps when scrolling | Precompute layout once after data change, memoize per `(date, block_set_hash)` | Felt at >30 blocks/day |
| `events.list` per planner page render with no cache | Flash of empty grid → events appear; quota exposure | Cache for the duration of a single page render (in-memory map keyed by date) | Quota concern at multi-user scale; UX concern at any scale |
| LLM plan generation blocking the UI thread | "Plan my day" feels frozen for 5–15s | Stream response or show progress UI; don't gate the page on plan completion | Always — UX trap from day 1 |
| Synchronous re-extraction of every Telegram message through the planner-action extractor (in addition to existing extractors) | Latency adds up; Telegram bot feels sluggish | Triage layer short-circuits to *one* extractor instead of fanning out | At any inbound message rate; compounded if multiple users |

---

## Security Mistakes

| Mistake | Risk | Prevention |
|---------|------|------------|
| Logging the OAuth `code` or refresh token | Token leak via logs / Datadog / shared file | Never log token values; log `gcal_connection_id` only. Add a logging filter that scrubs `Authorization:` headers |
| Storing refresh tokens in plaintext in SQLite | Disk-image leak compromises every user's calendar | Encrypt at rest using a per-user key derived from `JWT_SECRET` + `user_id`; document in deployment notes |
| Trusting the GCal-returned `attendees[].email` as known-good | Phishing-style event titles getting into Jarvis-rendered UI without escaping | Render all GCal-derived strings through React's default-escaping (default behavior — verify no `dangerouslySetInnerHTML` paths) |
| Sharing one Google OAuth client across multiple Jarvis deployments | One compromised deployment compromises all | Per-deployment OAuth client; document in self-hosting docs |
| Open-redirect on the OAuth callback | Token leak via redirect_uri abuse | Whitelist exact callback URLs in GCP console; never allow `?next=` query param to choose redirect |
| Telegram webhook secret reused as OAuth state secret | One leak compromises both | Separate secret for OAuth state CSRF token; rotate independently |

---

## UX Pitfalls

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| AI plans a day, user accepts, user later realizes overlap with a meeting they forgot to add to GCal | Trust collapses ("Jarvis ignored my dentist") even though it was the user's data error | Surface the GCal events Jarvis used in the plan-confirmation UI ("planning around: 9am standup, 2pm 1:1") so the user notices a missing event before confirming |
| Planner UI uses real-time current-time indicator that jumps to a different position when timezone is wrong | Confusing, looks broken | Block the planner page on `users.timezone` being set; can't render correctly without it |
| "Plan my day" generates plans that keep changing slightly between regenerations | Erodes trust ("did Jarvis really think about it?") | Set LLM temperature low (≤0.3) for plan generation; cache the plan within a session unless user explicitly says "regenerate" |
| End-of-day un-acted-on plan items vanish silently | "I planned to do X and Jarvis just deleted it" | Carry-forward unfinished blocks with a soft "yesterday" indicator; don't delete |
| GCal events shown identically to scheduled blocks | User can't tell what's a meeting (immutable) vs. a plan (movable) | Distinct visual treatment — meetings get a calendar icon, blocks get a different background; mutability cues match |
| Planner suggestions arrive at midnight via Telegram | Pings user when they're asleep | Respect quiet hours from Guidelines; default 10pm–8am suppression |
| User connects GCal and the planner immediately fills in 8 blocks without asking | Feels invasive — Jarvis acted unprompted | Connect-GCal flow ends at "ready to plan?" with explicit user action — no auto-plan-on-connect |

---

## "Looks Done But Isn't" Checklist

- [ ] **Google Calendar integration:** Often missing reauth-required UI state — verify by manually expiring a token and confirming the user gets a banner, not a silent empty calendar.
- [ ] **AI day-planner:** Often missing the deterministic constraint validator post-pass — verify by feeding a known-overlap test case and confirming the LLM's overlap is caught and re-prompted.
- [ ] **Timezone:** Often missing migration of existing wellbeing rollups to TZ-aware "today" — verify by running rollups for a user with non-UTC timezone and confirming "today" matches their local date.
- [ ] **Planner UI:** Often missing the three empty states (no GCal / no tasks / no Guidelines) — verify by manual QA in incognito with a fresh test user.
- [ ] **Tasks-domain extension:** Often missing audit of every consumer (Telegram, extraction, suggestions, widgets, weekly summary) for the new schedule semantics — verify by listing every reader of `tasks/service.py` and checking each.
- [ ] **Telegram triage:** Often missing the integration test for "ambiguous message that could be either task-action or planner-action" — verify by adding that test case explicitly.
- [ ] **Guidelines:** Often missing the soft/hard mode distinction — verify by checking the data model has `is_hard: bool` and the LLM prompt branches on it.
- [ ] **AI day-plan suggestion in bell:** Often missing — verify it's NOT in the bell (planner page only). If it ended up there, it's the wrong shape.
- [ ] **Cold-start adherence:** Often missing — verify Guidelines created today don't show "0% adherence" until the first unit period elapses.
- [ ] **Feature flag:** Often missing — verify `PLANNER_ENABLED=false` cleanly hides the planner page and disables the planner-action Telegram extractor.

---

## Recovery Strategies

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| GCal token died silently and user planned around stale events | LOW | Add the reauth-required UI state; backfill a migration that pings GCal once per user to flip status correctly |
| Timezone bug — users see times shifted | MEDIUM | Add `users.timezone`, force-prompt on next login, recompute display only (data is UTC) |
| AI scheduled over a meeting | HIGH | Trust damage — proactive Telegram apology + post-mortem; add validator if not already present; ship before any next plan suggestion |
| Telegram extractor routed wrong | MEDIUM | Add triage layer; replay misrouted messages from `ai_audit_logs` to validate fix |
| Tasks data corrupted by migration | HIGH | Restore from `make db-backup`; fix migration; re-run; this is exactly why backups must run before any tasks-schema deploy |
| Recurring task feature requested mid-milestone | MEDIUM | Stay disciplined — defer to v2.0b. Add to seeds. Don't expand scope mid-milestone |
| Empty planner page killing first impressions | MEDIUM | Add empty states retroactively; banner the existing-user with "we improved the planner setup"; minor recovery |

---

## Pitfall-to-Phase Mapping

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| 1. GCal token dies silently | GCal OAuth phase (early) | Manually revoke token in Google account; confirm reauth banner appears within 24h |
| 2. Timezone bugs | Foundation phase (Phase 1) | Test suite includes a non-UTC user; DST-window dates pass |
| 3. AI hallucinates schedule | Daily Planner core phase | Adversarial test cases force LLM to overlap; validator catches and re-prompts |
| 4. Cancelled GCal events not deleted from cache | GCal integration phase | Test: cancel event in GCal, re-render planner, confirm slot frees |
| 5. Telegram extractor collision | Telegram day-replan phase | Integration test exercising ambiguous messages |
| 6. Empty planner cold-start | Planner UI phase | QA from a fresh test user; design review of all three empty states |
| 7. Tasks-schema migration breaks consumers | Phase 1 (tasks extension) | Audit doc lists every consumer + which read function is updated |
| 8. Rigid Guidelines | Guidelines phase | Data model has `is_hard: bool`; LLM prompt branches |
| 9. Day vs week budget double-counting | Guidelines phase | One primary unit per Guideline; rolling 7-day for weekly |
| 10. Recurring tasks feature creep | Pre-milestone scoping | REQUIREMENTS.md explicitly defers; seed file exists |
| 11. SW lifecycle leak | Pre-milestone scoping | v2.0a planner emits zero notifications (asserted in PR review) |
| 12. AI plan suggestion shape | AI day-planning suggestions phase | Plan suggestions live on planner page, not bell |
| 13. Time grid layout jank | Planner UI phase | Render only active hours; visual QA at 30+ blocks |
| 14. Date-strip TZ mismatch | Planner UI phase | Date strip uses canonical `today()` |
| 15. GCal scope creep | GCal OAuth phase | Consent screen requests `calendar.readonly` only |
| 16. GCal quota | GCal integration phase | Per-render cache exists; no refresh-loop bug |
| 17. RailWidget stale data | Rail-widget integration phase | Documented in PR; manual refresh affordance present |
| 18. Telegram outbound flood | Telegram day-replan phase | Replan confirmations rate-limited 1/30 min |

---

## Sources

- [Google Calendar API Overview](https://developers.google.com/calendar/api/guides/overview) — recurring events, sync vs full-list, all-day vs timed event format (HIGH confidence)
- [Google OAuth 2.0 docs](https://developers.google.com/identity/protocols/oauth2) — refresh token expiration, 7-day testing-mode rule, 100-token-per-client cap, `invalid_grant` handling (HIGH confidence)
- Internal: `.planning/PROJECT.md` — wellbeing v1.5 architecture pattern (single-boundary, late-binding cross-domain reads), domain isolation rules
- Internal: `docs/TRACKING.md` Phase 3.5 open questions — service-worker scheduling, double-fire idempotence (acknowledged as deferred)
- Internal: `.planning/research/questions.md` Q1 — AI-prescription threshold pitfall (covered separately, this doc covers the *other* pitfalls)
- Internal: Memory note `feedback_fail_loud_not_silent.md` — fail-loud-not-silent pattern (informs Pitfall 1's "loud reauth UI" approach)
- Internal: Memory note `feedback_llm_food_no_default_serving.md` — LLM-fabricated values vs real values (parallels Pitfall 3's "LLM proposes, Python disposes")
- General LLM-as-scheduler failure-mode reasoning: drawn from project-context (LiteLLM existing patterns) plus general knowledge of LLM constraint-satisfaction limitations (MEDIUM confidence — would benefit from a phase-research deep-dive on AI scheduler benchmarks if Pitfall 3 mitigation is contested)
