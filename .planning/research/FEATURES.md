# Feature Research — Jarvis v2.0a Daily Planner (Planning Layer)

**Domain:** AI-assisted daily planner / time-blocking tool (single-user)
**Researched:** 2026-05-21
**Confidence:** HIGH for ecosystem-wide table-stakes; MEDIUM for vendor-specific differentiator details (verified via 2026 product pages, but mechanics behind paywalls)

## Scope Reminder

This research covers ONLY the v2.0a planning layer. Out of scope (already built or in later milestones):

- Goals, Tasks CRUD, Telegram free-form action, Bell suggestions, Companion rail, Journal extraction, Today narration, Weekly summary, Wellbeing browser sensor — **already built**
- Slot notifications, end-of-slot check-in, scheduler/cron, daily retro — **v2.0b fast follow**
- Calendar Defense (write to GCal), focus blocking, mood/focus dashboards — **Phase 5+**

The v2.0a question is: *what does a daily-planner UI need to feel like a real planner instead of a CRUD list, given that the AI extraction pipeline and cross-surface capture already exist?*

## Ecosystem Snapshot (2026)

| Product | Positioning | Auto-schedules? | GCal write? | Time budgets? | AI/chat replan? |
|---------|-------------|-----------------|-------------|---------------|-----------------|
| **Sunsama** | Calm, ritual-driven planner | No (manual time-block) | Yes (2-way) | Weekly category analytics, soft | Limited (AI assist for capture) |
| **Reclaim.ai** | Calendar AI defender | Yes — flex holds | Yes (2-way, hard) | Yes — "Habits" + Focus Time goals | Limited (rules-driven) |
| **Motion** | All-in-one autopilot | Yes — re-runs hundreds/day | Yes (2-way, hard) | Implicit via project deadlines | Limited (re-runs on change) |
| **Akiflow** | Power-user command bar | Drag-into-calendar (semi) | Yes (2-way) | Daily Rituals, no hard budgets | "Aki" assistant 2025+ |
| **Notion Calendar** (ex-Cron) | Calendar-first, task-aware | No | Yes | No | No |
| **Todoist** | Best-in-class capture | No | Read-only sync | No | Limited (smart sched suggestion) |
| **TickTick** | Eisenhower + Pomodoro | No | Read-only sync | No | No |

**Pattern split:**
- **Manual planners** (Sunsama, Akiflow, Todoist, TickTick) — user drags tasks into time slots; tool provides ritual + structure
- **Auto-schedulers** (Reclaim, Motion) — AI lays out the day from priorities + deadlines; user accepts/overrides
- **Hybrids** are rare. The user's "GPS model — reroute around disruptions, confirm via Telegram" maps closest to *manual draft → AI replan with confirm* — neither pure mode

**Where Jarvis sits:** unique. No competitor does *conversational replan via a separate chat surface (Telegram)* against a planner that *honors user-declared Guidelines* with *read-only calendar as constraint* and *AI extraction as the primary capture surface across all life domains*. The combination is the differentiator.

## Feature Landscape

### Table Stakes (Users Expect These)

Features any 2026-era daily planner has. Missing these = product feels like a CRUD list, not a planner.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| **Today view with scheduled tasks on a time axis** | Every planner has it (Sunsama, Motion, Reclaim, Akiflow); without a time axis it's just a list | M | Backend has `start_time`/`duration` already on tasks; UI is the gap |
| **Drag-to-schedule from list → time slot** | Sunsama's primary verb; expected even in keyboard-first tools | M | Reuses `@dnd-kit/core` already in repo for tasks page |
| **Priority-based default ordering** in unscheduled list | Universal (P1-5 in Todoist, P0-P4 in Reclaim, urgency labels in Motion) | S | Backend already has 1-5 priority; just sort + visual |
| **Today vs Upcoming vs Backlog views** | Standard 3-bucket triage (Todoist Today/Upcoming/Inbox; Sunsama This Week/Next Week) | M | List view + week-strip variant |
| **Board view (kanban) by status or priority** | TickTick, Todoist, Akiflow all offer it; user explicitly asked for "board + list" | M | dnd-kit columns; status or priority lanes |
| **Read-only calendar overlay (busy slots visible in planner)** | Notion Calendar, Akiflow, Sunsama all show GCal events as immovable blocks | M | First external API integration; OAuth + caching is the cost |
| **Inline task edit from time slot** (rename, defer, complete) | Every planner has this — clicking a scheduled block lets you act on it | M | Existing `apply_task_action` dispatcher covers all verbs |
| **"Plan my day" or daily-planning ritual entry point** | Sunsama's morning ritual is famous; even non-ritual tools (Motion, Reclaim) auto-trigger | M | Today page already has a narration block — extend with a "plan day" CTA |
| **Reschedule (defer to tomorrow / next week)** with one click | Every tool. Ctrl+arrow in Akiflow, swipe in mobile, drag in Sunsama | S | `apply_task_action(defer)` already exists — UI affordance only |
| **Recurring tasks** (daily/weekly habits scheduled into the planner) | Reclaim "Habits", Sunsama recurring, TickTick — table stakes | M | Backend lacks `recurrence` field on tasks; small schema add |
| **Time slot conflict awareness** (don't double-book) | Even non-AI planners flag overlap; AI planners block it | S | Local check during schedule mutation |
| **Search / filter unscheduled tasks** by goal, priority, age | Todoist, Sunsama — tables stakes once backlog exceeds ~20 items | S | Existing tasks list endpoint supports filters |
| **Mark slot complete / log session outcome** | Even simple ones (TickTick) log completed-at | S | `complete` action already exists; UI binding |

### Differentiators (Competitive Advantage — leverage Jarvis-specific assets)

Where Jarvis has unfair advantages: AI extraction across all life domains, Bell+Telegram surfaces, single-user simplicity, and grounded reflection from real domain data.

| Feature | Value Proposition | Complexity | Jarvis pattern leveraged |
|---------|-------------------|------------|--------------------------|
| **Conversational replan via Telegram** ("snooze the 3pm slot", "move my deep-work block to Friday") | No competitor does this. Sunsama/Motion/Reclaim are web-first; replan = open laptop. Jarvis already has free-form action extraction against active-task context | M | Extends `domains/telegram/inbound_disambiguation.py` + `ai/active_tasks_context.py` to include scheduled-slot context |
| **Goals-aware scheduling** ("you haven't tended Goal X in 5 days — surface a P2 task toward it for tomorrow's slot") | Reclaim/Motion plan from due-dates + priority. None plan from *user's stated long-term goals*. Jarvis has goals + tending narration today | M | Reuses `tending` block from today narration; goals service already provides "stale" signal |
| **Guidelines as soft constraints honored at plan time** ("4h focus/day", "no meetings before 10am") | Reclaim's "Habits" and "Focus Time goals" are similar but bound to calendar slots; Sunsama analytics report after-the-fact. Honoring at plan time is rarer | L | New `guidelines` domain; planner reads these; weekly summary reports adherence |
| **Cross-domain context in plan suggestions** ("you slept 5h — propose lighter day; you've been browsing 3h/day off-task — protect a focus block") | NO competitor reads physical/wellbeing/sleep context into the plan. Jarvis has fitness/sleep/wellbeing/mental data and AI extraction | M | Late-binding imports pattern (extraction.py:79-86); Bell suggestion materializer for "propose plan revision" |
| **Plan proposal as a Bell suggestion** (AI drafts a day, user approves/edits) | Motion auto-applies. Reclaim auto-applies with rollback. Jarvis approval-first model is differentiated and matches the "act then confirm" decision in PROJECT.md | M | Existing `pending_review` lifecycle + suggestions pipeline + materializer pattern |
| **Read-only GCal as constraint, not target** | Reclaim/Motion want to *write* defensive holds. Jarvis explicitly defers writes to Phase 5 Calendar Defense. v2.0a treats GCal as immutable input | M | Cleaner integration: just OAuth + read; no write conflict resolution |
| **Reasoning surfaced for every schedule decision** ("scheduled 9-10am because P1 + GCal busy 10-12 + Guideline 'no deep work after 3pm'") | Motion/Reclaim are black boxes. Jarvis already audit-logs every AI action; surfacing is one query | S | `audit` domain already captures this; UI binds it to schedule changes |
| **Snooze comments feed pattern mining** (deferred to v2.0b/Phase 4 but unique) | Sunsama tracks completion; nobody mines *the user's free-text reasons for slipping* | (deferred) | TRACKING.md Phase 4 — Snooze-Comment Mining |
| **Single source of truth across web + Telegram + extension** | Competitors live on web only or web+mobile; replan from anywhere is uniquely Jarvis | inherent | Existing `input_sources` + cross-surface AI grounding |

### Anti-Features (Commonly Requested, Often Problematic)

Things that look like must-haves and aren't.

| Feature | Why Requested | Why Problematic | Alternative |
|---------|---------------|-----------------|-------------|
| **Two-way Google Calendar write** (Jarvis creates/edits GCal events) | Reclaim and Motion do it; users assume any calendar-aware planner writes back | Conflict resolution explosion: who wins on calendar edit? Requires write OAuth scope, much harder approval flow. Phase 5 Calendar Defense is where this earns its complexity | Read-only in v2.0a; planner stores its own time slots in tasks table, GCal is constraint only. Defer write to Phase 5 |
| **Real-time auto-replan on every change** (Motion-style "hundreds of replans per day") | "AI should just figure it out" feels magical | Black box → user loses control; PROJECT.md decided "Act then confirm (Phase 1)"; auto-replan also conflicts with single-user $0-infra constraint (constant LLM calls) | Replan on user request only — via web "Re-plan" button or Telegram "replan around 3pm meeting" |
| **Mobile native app (iOS/Android)** | Sunsama, Motion, Akiflow all ship mobile apps | Doubles maintenance for single-user app; Telegram already covers on-the-go capture/replan; PROJECT.md "Out of Scope: Mobile app — web + Telegram is the surface set" | Telegram is the mobile surface. Daily plan view will need to render readable on Telegram (text card) for mobile glance |
| **Multi-calendar sync** (read 5 GCals, Outlook, Apple) | Akiflow markets unified calendars | First milestone needs ONE calendar working end-to-end; multi-account OAuth is a side quest | Single GCal account in v2.0a; multi-calendar deferred |
| **Pomodoro / focus timer in the planner** | Sunsama, TickTick, Akiflow include them | Slot notifications + end-of-slot check-in (v2.0b) replace this with richer signal capture; building both is duplicative | Defer to v2.0b. Slot logging is the better data source |
| **Project/team/sharing features** | Project-management adjacency (Motion, Asana sync) | Single-user app constraint (PROJECT.md "Out of Scope: Shared/multi-user data") | Goals are the closest abstraction; no projects |
| **Drag tasks from external tools** (Linear, Asana, Jira inbox) | Sunsama/Akiflow's whole pitch | Single-user life-coach app, not work-task aggregator. AI extraction from journal/Telegram is the equivalent | Don't build connectors — capture is via prose ("today I need to ship the dashboard") |
| **Hard time budgets that block scheduling** ("you've used 4h focus, can't add more") | Reclaim flexible holds get close | User explicitly mentioned "4h focus/day" as a Guideline — but locking out is brittle. Soft warnings beat hard caps | Guidelines are soft — surface as "over budget" warning + reasoning; planner still allows |
| **Auto-detect priority from text** without showing the inference | Motion/Reclaim do this opaquely | PROJECT.md: "AI infers from language, user can override". Inference must be visible & overridable | Show priority as suggestion with rationale; user one-click confirms |
| **Estimated-time prediction from past tasks** | Motion's headline feature | Cold-start problem, single-user data is too sparse for ML. Defer until end-of-slot check-ins (v2.0b) provide actuals | Use user-declared `duration` only in v2.0a; revisit after 4-6 weeks of slot data |

## Feature Dependencies

```
[Calendar OAuth + read]
   └─requires─> [Settings UI: connect GCal]
       └─enables─> [Calendar overlay in planner]
           └─enables─> [Plan-time conflict detection]

[Tasks UI: list + board views]
   └─requires─> [Existing tasks backend (already built)]
   └─enables─> [Drag-to-schedule]
       └─requires─> [Time-axis day view]
           └─enables─> [Inline edit from slot]
                └─uses────> [apply_task_action dispatcher (already built)]

[Guidelines domain]
   └─enables─> [Plan-time honor of budgets/rules]
       └─uses────> [Plan proposal as Bell suggestion]
           └─uses────> [Existing suggestions pipeline + materializers]

[Telegram conversational replan]
   └─requires─> [Scheduled-slot context in active-task context builder]
       └─uses────> [ai/active_tasks_context.py + inbound_disambiguation.py (already built)]
   └─requires─> [Plan mutation endpoints exposed to extraction]

[Goals-aware scheduling]
   └─uses────> [Existing goals domain + tending narration]
       └─enhances─> [Plan proposal as Bell suggestion]

[Cross-domain context in plan]
   └─requires─> [Late-binding imports from ai/extraction.py to fitness/sleep/wellbeing services]
       └─enhances─> [Plan proposal as Bell suggestion]
```

### Dependency Notes

- **Calendar overlay requires GCal OAuth FIRST.** This is the highest-risk new tech — first external-API integration in the project. Treat as its own phase or early in the planner phase. Read-only scope keeps OAuth simpler.
- **Drag-to-schedule requires time-axis UI before list-only view ships.** Tempting to ship list-only first; resist — without time slots, "schedule" is just "set a date".
- **Telegram replan requires the planner to be queryable AND mutable from extraction context.** Active-task context already passes tasks to LLM; need to add scheduled slots + GCal events as additional context blocks.
- **Plan-as-Bell-suggestion is the keystone differentiator** — leverages every existing AI surface (extraction → suggestion → materializer → bell → Telegram mirror). Phase ordering should privilege this even if "manual schedule" ships first.
- **Guidelines depend on the planner UI existing** — no point honoring budgets if you can't see them on the day. Build planner first, then layer Guidelines.

## MVP Definition

### Launch With (v2.0a — this milestone)

The smallest planner that behaves like a planner, leverages Jarvis's AI advantage, and the user explicitly asked for. Listed in suggested phase order:

- [ ] **Tasks UI: list view with priority + scheduled-time fields** — replace today's basic tasks page; show P1-5 + start_time/duration; bucket Today/Upcoming/Backlog. *Complexity: M. Pattern: standard React Query + dnd-kit.*
- [ ] **Tasks UI: board view (priority lanes)** — kanban by priority; drag between lanes flips priority. *Complexity: M. Reuses dnd-kit; backend already supports priority update.*
- [ ] **Day view with time axis (Today's plan)** — vertical time strip; scheduled tasks render as blocks; drag to reschedule within day. *Complexity: M-L. Core planner UX.*
- [ ] **Google Calendar read-only integration** — OAuth flow, store refresh token, periodic pull, render busy slots as immovable blocks behind tasks. *Complexity: L. First external API; biggest tech risk.*
- [ ] **Recurring tasks** — schema add for recurrence rule; planner expands into instances; complete-instance vs complete-series. *Complexity: M. Required for Habits/Guidelines to feel real.*
- [ ] **Guidelines domain (CRUD + planner-honor)** — time budgets ("4h focus/day", "1h personal/day") + rules ("no meetings before 10am"). Planner shows budget consumption; warns on over-budget. *Complexity: M-L. New domain.*
- [ ] **Plan proposal as Bell suggestion** — AI generates a draft day from goals + active tasks + Guidelines + GCal constraints + cross-domain context (sleep/wellbeing) → emits a `plan_proposal` suggestion → user approves → plan materializes (start_times set on tasks). *Complexity: L. Highest-value differentiator.*
- [ ] **Telegram conversational replan** — extend free-form action extraction to handle slot-level mutations ("move 3pm to Friday", "snooze deep-work block", "what's on my plan?"). *Complexity: M. Extends existing patterns.*
- [ ] **Reasoning surfaced for AI plan decisions** — every AI-driven slot has a "why this slot" tooltip / sidebar text from audit log. *Complexity: S. Audit data already captured.*

### Add After Validation (v2.0b — fast follow, already scoped in TRACKING.md)

Defer until v2.0a proves the planner is used. These close the execution loop.

- [ ] **Slot notifications + start/snooze/cancel with comment** — execution-side capture (per TRACKING.md Phase 3.5)
- [ ] **End-of-slot check-in** — outcome capture (per TRACKING.md Phase 3.5)
- [ ] **Cron / APScheduler infrastructure** — required for daily retro generation, weekly Guideline adherence rollup
- [ ] **Daily Retro on Today + Journal** — auto-generated end-of-day recap

### Future Consideration (v2.1+ / Phase 4-5)

- [ ] **Snooze-comment mining** — needs slot data accumulation (Phase 4)
- [ ] **AI feedback loop / User Memory** — needs slot outcomes corpus (Phase 4)
- [ ] **Calendar Defense (write to GCal)** — Phase 5; deliberate deferral
- [ ] **Estimated-time prediction from history** — needs end-of-slot actuals (Phase 4+)
- [ ] **Specialized coaches (focus, fitness)** — Phase 5

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| Tasks list view (priority + sched fields) | HIGH | LOW | P1 |
| Tasks board view (priority lanes) | MEDIUM | LOW-MEDIUM | P1 |
| Day view with time axis | HIGH | MEDIUM | P1 |
| Google Calendar read-only | HIGH | HIGH (new tech, OAuth) | P1 |
| Recurring tasks | MEDIUM-HIGH | MEDIUM | P1 |
| Guidelines domain + planner-honor | HIGH (user explicitly named) | MEDIUM-HIGH | P1 |
| Plan proposal as Bell suggestion | VERY HIGH (keystone differentiator) | MEDIUM-HIGH | P1 |
| Telegram conversational replan | HIGH (user named "GPS model") | MEDIUM | P1 |
| Reasoning surfaced for AI decisions | MEDIUM | LOW | P2 — bundle with plan proposal |
| Drag from list to time slot | HIGH | MEDIUM | P1 |
| Inline edit from time slot | MEDIUM | LOW | P1 — uses existing dispatcher |
| Reschedule one-click | MEDIUM | LOW | P1 |
| Search/filter unscheduled | MEDIUM | LOW | P2 |
| Cross-domain context (sleep/wellbeing in plan) | MEDIUM-HIGH | LOW (existing services) | P2 — bundle with plan proposal |
| Slot notifications | HIGH | HIGH (Web Notifications + SW) | **v2.0b** |
| End-of-slot check-in | HIGH | MEDIUM | **v2.0b** |
| Daily Retro | MEDIUM | MEDIUM (needs cron) | **v2.0b** |

**Priority key:**
- P1: Must have for v2.0a launch
- P2: Should have, can be bundled or trimmed
- v2.0b: Explicitly out of scope per user decision; named for rollover clarity

## Competitor Feature Analysis

| Feature | Sunsama | Reclaim | Motion | Akiflow | Notion Cal | Todoist | TickTick | **Jarvis v2.0a** |
|---------|---------|---------|--------|---------|------------|---------|----------|------------------|
| Time-axis day view | Yes | Yes (calendar-native) | Yes | Yes | Yes | No | Partial | **Yes** |
| Manual drag-schedule | Yes (primary) | Override only | Override only | Yes | No | No | Yes | **Yes** |
| AI auto-schedule | No | Yes | Yes (always-on) | Partial (Aki) | No | No | No | **Suggestion-mode (approve-first)** |
| GCal read | Yes | Yes | Yes | Yes | Yes | Yes | Yes | **Yes** |
| GCal write | Yes (2-way) | Yes (defensive holds) | Yes | Yes | Yes | No | No | **No (Phase 5)** |
| Time budgets | Soft (analytics) | Yes (Habits + Focus goals) | Implicit (deadlines) | Daily Rituals | No | No | No | **Yes (Guidelines, soft)** |
| Conversational replan | No | No | No | Aki voice/chat (web) | No | No | No | **Yes (Telegram)** |
| Reasoning surfaced | Limited | Limited | Limited | Limited | N/A | N/A | N/A | **Yes (audit-backed)** |
| Cross-domain context (sleep/health/attention) | No | No | No | No | No | No | No | **Yes (extraction layer)** |
| Goals-driven scheduling | Weekly review | No | No | Goals feature (manual) | No | No | No | **Yes (tending pattern)** |
| Daily ritual / shutdown | Yes (signature) | No | No | Yes | No | No | No | **Today narration extends; retro = v2.0b** |
| Recurring/Habits | Yes | Yes | No (events only) | Yes | No | Yes | Yes | **Yes (v2.0a)** |
| Auto-replan on calendar change | No | Yes | Yes | No | No | No | No | **No (user-initiated only — by design)** |
| Multi-source capture | Inbox connectors | Slack/email | Email | Universal inbox | Tasks via Notion | App-only | App-only | **Telegram + Journal + extension** |

**Synthesis:** Jarvis's combination of (a) **read-only GCal** + (b) **soft Guidelines honored at plan time** + (c) **conversational replan via Telegram** + (d) **plan as approve-first Bell suggestion** + (e) **cross-domain context from sleep/wellbeing/fitness** is unique. No competitor has even three of these together.

## Pattern Reuse Cheat Sheet (for downstream phases)

| New v2.0a Feature | Existing Jarvis Pattern Reused |
|-------------------|---------------------------------|
| Tasks board/list/day views | dnd-kit (tasks page); React Query (`["weekTasks", weekStart]` style); Tailwind 4 + paper.design tokens |
| GCal OAuth | First external integration of its kind — set pattern here for future. Stash refresh token in user settings; httpx async client; periodic pull (caller-initiated for v2.0a, cron in v2.0b) |
| Plan proposal | Suggestion → approve → materializer pipeline (`domains/suggestions/`) |
| Telegram replan | `domains/telegram/inbound_disambiguation.py` + `ai/active_tasks_context.py` extension; reuses `apply_task_action` dispatcher |
| Recurring tasks | Schema-add only; recurrence expansion at read time (don't pre-materialize instances) |
| Guidelines domain | Standard domain pattern: `models.py` / `service.py` / `router.py` / `schemas.py` |
| Cross-domain context for plan | Late-binding imports (extraction.py:79-86 pattern); read via service functions only; wellbeing through `summary()` boundary |
| Reasoning surfaced | Existing audit log + new tooltip UI |
| Plan mutation from Telegram | Mirrors `apply_task_action` audit + bell pattern; outbound bell mirrors to Telegram automatically |

## Open Questions for /gsd:new-milestone Refinement

1. **GCal scope:** single account assumed, but confirm — user mentioned just "Google Calendar (read-only)"; multi-account explicitly out
2. **Guidelines granularity:** per-day-of-week? Rolling weekly? Hard vs soft? (Recommendation: soft caps, daily by default with weekly rollup; user explicitly said "soft" framing in prior notes)
3. **Recurring task semantics:** does completing one instance affect future instances? Standard answer is no, but confirm
4. **Plan proposal trigger:** auto-emit each morning at fixed time (requires v2.0b cron) vs user-initiated "Plan my day" CTA on Today page (works in v2.0a alone). Recommendation: user-initiated for v2.0a; auto-trigger after cron lands
5. **Replan mutation safety:** does Telegram "move my 3pm" require approval, or auto-apply? Pattern says auto-apply for high-confidence task actions today; same heuristic for slot moves likely fine

## Sources

Verified 2026-05-21:
- Sunsama feature page (https://www.sunsama.com/) — HIGH confidence on rituals, time-blocking, 2-way GCal
- Reclaim.ai feature page (https://reclaim.ai/) — HIGH confidence on Habits, Focus Time goals, flex holds
- Motion feature page (https://www.usemotion.com/) — HIGH confidence on auto-replan model, all-in-one positioning
- Akiflow feature page (https://akiflow.com/) — MEDIUM confidence (page is light); Aki AI assistant + universal inbox confirmed
- Notion Calendar product page (https://www.notion.com/product/calendar) — HIGH confidence on read-only-style multi-cal + Notion-task tie-in
- TickTick (https://ticktick.com/) — HIGH confidence on Eisenhower + Pomodoro + sync model
- Todoist features (https://todoist.com/features) — HIGH confidence on natural language + filters; AI features absent on this page

Internal context:
- `.planning/PROJECT.md` — current state, constraints, key decisions
- `.planning/notes/next-milestone-daily-planner.md` — scope decisions for this milestone
- `.planning/notes/focus-page-concept.md` — successor milestone, informs anti-feature framing
- `docs/TRACKING.md` Phase 3 / 3.5 / 4 — forward roadmap

---
*Feature research for: Jarvis v2.0a Daily Planner (Planning Layer)*
*Researched: 2026-05-21*
