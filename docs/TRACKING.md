# Jarvis — Personal Life Coach

> "What you are is the sum of what you do."

## Vision
A personal AI life coach that takes goals as input, plans actions, and turns them into outcomes. Web dashboard as the command center, Telegram bot for quick capture on the go.

## Deployment Model
Self-hosted family edition. Multiple family members each get their own account with isolated data. Distributed as a Docker image for easy self-hosting on a cheap VPS.

## Tech Stack
- **Frontend:** React (Vite)
- **Backend:** Python (FastAPI)
- **Auth:** Email + password (bcrypt), JWT sessions
- **Database:** SQLite (via SQLAlchemy, all records scoped to user_id)
- **AI:** Flexible LLM layer (DeepSeek today, local models later)
- **Calendar:** Google Calendar API
- **Messaging:** Telegram Bot API
- **Deployment:** Docker image, GCP Cloud Run (free tier: 2M req/mo) + persistent volume for SQLite

---

## Product Decisions (from design grilling)

| Topic | Decision |
|-------|----------|
| Core differentiator | AI-native — write naturally, Jarvis extracts/acts/tracks |
| AI action mode | Act then confirm (Phase 1), autonomous behind feature flag (Phase 2) |
| Coaching personality | Curious by default — ask "what's the bottleneck?" before pushing harder |
| Push level | User-adjustable 1-5 scale, default inquisitive |
| Day re-planning | GPS model — reroute around disruptions, confirm via Telegram |
| Task priority | Universal 1-5 scale, AI infers from language, user can override |
| Privacy | Trust-based (Phase 1), per-user encryption at rest (Phase 2) |
| Journaling mode | Configurable per user — evening review (default) or continuous capture |
| Streaks/motivation | Progress metrics primary, forgiving consistency rate secondary |
| Data model | 4 core domains + generic events (see below) |
| Extensibility | Hub of personal ecosystem — learning, finance, etc. plug in later |

### Core Data Domains
| Domain | Scope | Key fields |
|--------|-------|------------|
| Physical Fitness | Workouts, weight, body metrics | weight, exercise type, duration, reps, sets, body measurements |
| Nutrition | Meals, water, supplements | meal type, description, calories (optional), water intake |
| Sleep | Sleep/wake, quality, naps | bed time, wake time, quality score, naps |
| Mental Fitness | Focus, mood, energy, meditation, mindfulness | session type, duration, mood score, energy level, distraction count, flow state, emotional notes |
| Generic Events | Everything else (social, errands, learning, finance) | event_type, category, JSON data — can graduate to core domain later |

---

## Status at a Glance

| Phase | Status | Notes |
|-------|--------|-------|
| **Phase 1: Foundation** | `done` | All 10 components complete |
| **Phase 2: MVP** | `done` | 5 planned + 13 additional components |
| **Phase 3: Active Coaching** | `in progress` | Task manager, Telegram bot, daily planner |
| **Phase 3.5: Execution & Reflection** | `not started` | Slot notifications, end-of-slot check-in, daily retro |
| **Phase 4: Personalized Planning** | `not started` | Guidelines, snooze-comment mining, AI feedback loop, user memory, intelligent scheduling |
| **Phase 5: Depth** | `not started` | Encouragement, chat, voice, specialized coaches, calendar defense |
| **Phase 6: AI-Native Ordering** | `not started` | Smart column sorting, priority inference, board insights |
| **Phase 7: Hardening** | `not started` | Password reset, account recovery (deferred — lower priority than shipping product) |

### What's Built (Backend)
| Feature | Endpoints | Domain |
|---------|-----------|--------|
| Auth | register, login, profile | `core/auth` |
| Goals CRUD | list, create, update, delete | `domains/goals` |
| Goal Progress | create, list by goal | `domains/goals/progress_service` |
| Tasks CRUD | list, create, update, delete (filterable) | `domains/tasks` |
| Fitness CRUD | list, create, update, delete | `domains/fitness` |
| Nutrition CRUD | list, create, update, delete | `domains/nutrition` |
| Sleep CRUD | list, create, update, delete | `domains/sleep` |
| Mental CRUD | list, create, update, delete | `domains/mental` |
| Events CRUD | list, create, update, delete | `domains/events` |
| Input Sources | list inputs | `core/inputs` |
| Suggestions | list, count, dismiss, bulk, edit, approve → materialize | `domains/suggestions` |
| Weekly Summary | generate, list | `domains/weekly_summaries` |
| User Settings | get, update (push level, widgets, rail) | `domains/settings` |
| Journal | save (autosave), get by date, recent, list dates | `domains/journal` |
| AI Extraction | triage + extract journal → suggestions | `ai/extraction` |
| Today Narration | LLM greeting + tending goals | `ai/narration` |
| Widgets | 10 widgets (streak, momentum, open goals, etc.) | `widgets/` |
| Audit | read-only AI action log | `domains/audit` |
| Logging | request ID middleware, structured per-layer logging | `core/logging` |
| Comments | list, create (text+image), update, delete; sign-upload + finalize attachments | `domains/comments` (GCS-backed) |
| Task Actions | `apply_task_action` dispatcher (comment / complete / skip / defer / schedule), audit-logged | `domains/tasks/actions.py` |
| Telegram Reply | reply-to-task fast path: keyword + LLM classifier dispatches against the original task | `domains/telegram/inbound_reply.py` |
| Telegram Free-form Action | AI extracts `task_action` from free-form text against active-task context; auto-applies when confident, otherwise stages inline-keyboard buttons | `domains/telegram/inbound_disambiguation.py`, `ai/active_tasks_context.py` |
| Telegram Photo Ingest | streams Telegram photos → GCS → detached `comment_attachments` | `domains/telegram/photo_ingest.py` |

### What's Built (Frontend)
| Page/Component | Route/Location | Description |
|----------------|----------------|-------------|
| Login / Register | `/login`, `/register` | Warm-palette auth pages |
| Today | `/` | LLM narration, greeting, tending block |
| Journal | `/journal` | Autosave entry, date strip, read-only past entries |
| Goals | `/goals` | Card list, natural language creation |
| Progress | `/progress` | Consistency streak, domain body, goal momentum |
| Weekly Summary | `/weekly-summary` | Narrative, patterns, wins, reflection |
| AppShell | layout | Top nav with verb dropdowns, companion rail |
| Bell Dropdown | component | Suggestion cards, inline edit, approve/dismiss |
| Companion Rail | component | 10 widgets with drag reorder + edit mode |
| DateStrip | component | Horizontal date navigation for journal history |
| Design System | tokens | Tailwind v4, Fraunces + Inter, warm palette |
| Mobile/A11y | responsive | Hamburger nav, stacked rail, keyboard focus trapping |
| Comments | `TaskDetailModal` | Inline thread with text + image comments; paste/drop image, signed-URL upload with progress; lightbox (ARIA dialog, focus trap, body scroll lock); count chip on `TaskCard` |

---

## Components (Original Vision)

| # | Component | Description | Status | Depends On |
|---|-----------|-------------|--------|------------|
| 1 | **Foundation** | Project scaffolding, auth, DB models, LLM abstraction, API skeleton, Docker | `done` | — |
| 2 | **Goal Tracker** | Set goals, track progress, milestones | `done` | 1 |
| 3 | **Task Manager** | Capture todos, prioritize, link to goals, clear reasoning for priority | `not started` | 1, 2 |
| 4 | **Daily Planner** | Plan days from goals + Google Calendar, pacing/rest logic, birthdays | `not started` | 1, 2, 3 |
| 5 | **Journal & Diary** | Daily entries, AI extraction, date history, feedback loop | `done` | 1 |
| 6 | **Telegram Bot** | Quick capture ("call amma", "bike service"), natural language → tasks/notes | `not started` | 1, 3 |
| 7 | **Encouragement Engine** | Streaks (with rest days), progress viz, motivational nudges, saved insights | `not started` | 1, 2, 5 |
| 8 | **Specialized Coaches** | Fitness, focus, etc. — life coach delegates to domain experts | `not started` | 1, 2, 7 |
| 9 | **Chat Interface** | Conversational AI on the web dashboard for journaling and planning | `not started` | 1, 5 |
| 10 | **Password Reset** | Email-based password reset + account recovery for self-hosted users | `not started` | 1 |

---

## Build Order

```
Phase 1: Foundation                                              ✅ DONE
  └─ Project setup, auth, DB (all domains), LLM layer, API skeleton, React shell, Docker

Phase 2: MVP (smallest Jarvis you'd use nightly)                 ✅ DONE
  ├─ Goals — CRUD + natural language creation + goal progress     ✅
  ├─ Journal — autosave entry + date strip history                ✅
  ├─ AI Extraction — triage + extract → suggestions pipeline      ✅
  ├─ Progress Dashboard — widget-powered (streak, domain, momentum) ✅
  ├─ Weekly Summary — narrative, patterns, wins, reflection       ✅
  ├─ [added] Suggestions workflow — bell dropdown, inline edit, materializers ✅
  ├─ [added] Today narration — LLM greeting + tending goals      ✅
  ├─ [added] Companion rail — 10 widgets, edit mode, reorder     ✅
  ├─ [added] User settings — push level, widget order, rail      ✅
  ├─ [added] Design system — warm palette, Fraunces + Inter      ✅
  ├─ [added] Mobile + accessibility                              ✅
  ├─ [added] Structured logging — request IDs, per-layer logging ✅
  └─ [added] Goal progress — extraction, narration, weekly summary ✅

Phase 3: Active Coaching
  ├─ Task Manager — prioritize, link to goals, AI reasoning for priority
  ├─ Telegram Bot — quick capture + day re-plan confirmations (core to planner)
  └─ Daily Planner — plan days from goals + Google Calendar, GPS rerouting

Phase 3.5: Execution & Reflection
  (natural completion of Daily Planner — scheduled days are only useful if Jarvis helps you
   execute them and reflect on how they went. Splits out of Phase 3 to keep Phase 3 shippable.)
  ├─ Slot Notifications & Session Logging — browser notifications at scheduled slot start
  │  Flow: notification fires → user picks Start / Snooze / Cancel, each with optional comment
  │    - Start: log start time + optional "kickoff" comment
  │    - Snooze: ask why (quick reasons + free text), reschedule within the day
  │    - Cancel: ask why, free the slot
  │  Heuristics:
  │    - Repeated snoozes on same slot → suggest cancel + re-plan rather than death-by-a-thousand-pushes
  │    - After a cancel/skip, optionally let user add a compensating slot elsewhere in the day
  │  Platform: Web Notifications API for web app first; extend to native Mac app later
  │    (open question: service worker / background scheduling — web notifications only fire when tab/SW alive)
  │  Signal value: every start/snooze/cancel + comment is a behavioral data point →
  │    THE primary data source feeding Phase 4 (snooze mining, feedback loop, intelligent scheduling)
  ├─ End-of-Slot Check-in — companion to Start notification; closes the execution loop
  │  Flow: slot end time reached (or user marks done) → prompt: finished? 1-5 how'd it go? optional note
  │  Captures: actual duration, completion state, self-rated session quality, free-text reflection
  │  Why it matters: without this, we know when slots *started* but not whether they *worked* —
  │    half the signal. Pairs with Slot Notifications above.
  │  Open questions:
  │    - Auto-prompt at end vs. wait for user to mark done? (auto likely wins — else we lose data)
  │    - How many 1-5 ratings before it's annoying? (maybe just one: "how did that go?")
  ├─ Scheduler / Cron Infrastructure — in-process scheduler for periodic jobs
  │  Prerequisite for Daily Retro (end-of-day cron), Phase 4 snooze mining, weekly summary generation.
  │  Leaning: APScheduler (AsyncIOScheduler) inside the FastAPI process, running on the same pod.
  │    - Rationale: double-fire is acceptable (jobs written to be idempotent), so no need for
  │      managed exactly-once scheduling (Cloud Scheduler, Composer, etc.) — keeps cost at $0.
  │    - Jobs live in `backend/app/jobs/`, each a plain function taking a DB session,
  │      so they're testable without the scheduler and callable on-demand via HTTP too.
  │  Open questions (brainstorm at implementation time):
  │    - In-process APScheduler vs. system cron sidecar vs. separate worker process
  │    - How to guard against double-fire if we ever scale to >1 replica
  │    - Manual-trigger HTTP endpoints for jobs (for debugging / forcing reruns)
  │    - Observability: where do job runs get logged, how do failures surface
  └─ Daily Retro — auto-generated end-of-day recap, surfaced where the user already looks
     Content: 3-ish lines — planned vs. completed count, slot outcomes, notable snooze/cancel reasons
       Example: "Planned 7, completed 5. Both personal-project slots snoozed — cited 'tired after work'."
     Surfaces:
       - Today page (day-of / morning after)
       - Journal page right rail (retro for the date being viewed)
     Generation: LLM pass over the day's slot events + completed tasks, short-form like weekly summary
     Open questions:
       - When does it generate? (end of day cron? first page load after 9pm? on demand?)
       - Does it write to journal/input_sources, or live in its own table?

Phase 4: Personalized Planning
  ├─ Guidelines — user-declared rules + time budgets that shape day planning
  │  (umbrella covering both categories: time budgets AND rules/constraints)
  │  Examples:
  │    - Time budgets: "4h focus work/day on office stuff", "1h personal project/learning per day"
  │    - Rules: "no meetings before 10am", "protect Friday afternoons", "gym 3x/week"
  │  Rough scope: CRUD for guidelines, daily planner honors them when proposing a day,
  │  weekly summary reports adherence, guidelines feed into Intelligent Scheduling below.
  │  Open questions (defer to brainstorming when we build this):
  │    - How rigid vs. soft are guidelines? (hard cap vs. target with slack)
  │    - Do they compose with goals/tasks or override them?
  │    - Per-day, per-week, or rolling budgets?
  │    - Do rules apply to all days or day-of-week specific?
  ├─ Snooze-Comment Mining — cluster + surface patterns in snooze/cancel comments from Phase 3.5
  │  The free-text reasons users give when deferring a slot are a gold mine —
  │  their own words for why plans fail. Over weeks these group into meaningful patterns.
  │  Example surfaces:
  │    - "You snooze workouts 40% of the time citing 'tired' — try morning slots?"
  │    - "Personal-project slots get cancelled most on Mondays — protect them from meetings?"
  │  Inputs: comments + metadata (time, task, category, mood if available)
  │  Open questions:
  │    - Embedding-based clustering vs. LLM summarization vs. both
  │    - When to surface — weekly summary? in-app nudge? dedicated insights view?
  │    - Minimum data threshold before insights are trustworthy (cold-start problem)
  ├─ AI Feedback Loop — feed task outcome signals into prompts for smarter suggestions
  │  (requires: slot_events + end-of-slot check-ins from Phase 3.5)
  ├─ User Memory — per-user preference store for AI personalization
  │  (task difficulty perception, energy patterns, drudgery tolerance, scheduling style)
  │  Research: embedding-based memory vs structured preference table vs hybrid
  ├─ Intelligent Scheduling — AI learns from outcomes to improve time estimates,
  │  task distribution, and drudgery balancing across days/weeks
  │  (consumes Guidelines as constraints; consumes User Memory as soft preferences)
  └─ Cron Infrastructure — proper scheduled job support (APScheduler or Cloud Run cron)
     (Phase 3 piggybacks goal decomposition on weekly summary trigger as interim)

Phase 5: Depth
  ├─ Encouragement Engine — forgiving streaks, progress metrics, nudges
  ├─ Chat Interface — conversational AI on dashboard for journaling
  ├─ Voice Input — voice-to-journal for lower friction capture
  ├─ Specialized Coaches — fitness, mental fitness, etc.
  ├─ Calendar Defense — Jarvis actively protects Guidelines time budgets from meetings/Slack
  │  Idea: once Guidelines declare "4h focus/day", Jarvis graduates from "planner honors them"
  │  to "Jarvis fights for them" — auto-block calendar holds, DnD scheduling, real-time nudges
  │  ("90 min of focus left today, it's 3pm").
  │  Rough surface area:
  │    - Two-way Google Calendar write (currently read-only)
  │    - Integration with macOS Focus modes / Slack status (later)
  │  Open questions:
  │    - How aggressive? (silent auto-block vs. suggest-and-confirm)
  │    - What happens when defense conflicts with incoming meetings — who wins?
  │    - Slack/Teams write integration is a bigger commitment than Google Calendar
  └─ [deferred from Phase 2] Journal conversational rail search

Phase 6: AI-Native Ordering
  ├─ Smart Column Sorting — AI-driven card ordering within board columns
  │  (replace static sort functions with AI-ranked ordering based on urgency,
  │   energy patterns, task dependencies, and user behavior signals)
  │  Prep: Phase 3 board encapsulates sort-per-column behind a function interface
  ├─ Priority Inference — AI adjusts task priority dynamically based on context
  │  (deadline proximity, goal alignment, user energy/time-of-day patterns)
  └─ Board Insights — AI-generated column summaries and triage suggestions
     ("3 overdue tasks — want me to reschedule?", "backlog growing — time to prune?")

Phase 7: Hardening
  └─ Password Reset — email-based reset flow, token table, account recovery
     (requires: email delivery infra — first user of it in the project)
     Deprioritized: single-user / family self-hosted deployments can reset via DB edit;
     revisit once the product is actually shipping to users who aren't in the same house.
```

## Deviations from Original Plan

| Area | Original Plan | What Actually Happened |
|------|---------------|----------------------|
| UI framework | Shadcn/ui component library | Custom design system with warm palette, own tokens |
| Layout | 3-panel layout | Top nav + companion rail (AppShell) |
| Suggestions | Part of "AI Extraction" | Grew into its own domain with bell dropdown, inline edit, materializers |
| Goal Progress | Goals were static CRUD | Own model, migration, extraction pipeline, narration integration |
| Widgets | Not planned | 10 companion rail widgets emerged to enrich the dashboard |
| Logging | Not planned for Phase 2 | Added structured logging with request IDs for observability |
| Journal history | Not detailed | Designed date strip (Phase 2) + conversational search (deferred Phase 4) |
| Tasks domain | Backend CRUD exists (Phase 1 skeleton) | Full task manager UI deferred to Phase 3 |

---

## Design Decisions Log

| Date | Decision | Reasoning |
|------|----------|-----------|
| 2026-04-28 | React + FastAPI + SQLite | Lightweight for family use, cheap to host, fast to iterate |
| 2026-04-28 | Self-hosted family edition | Multi-user with data isolation, Docker image for easy deployment |
| 2026-04-28 | Email + password auth | Simple, no external OAuth deps, works fully offline/self-hosted |
| 2026-04-28 | GCP Cloud Run over AWS Lambda | Lambda ephemeral FS breaks SQLite; Cloud Run runs containers with persistent volumes, generous free tier |
| 2026-04-28 | No GCP ADK | ADK is Gemini-centric, conflicts with provider-agnostic LLM layer goal |
| 2026-04-28 | Flexible LLM layer | DeepSeek now, local models for simple tasks later, no lock-in |
| 2026-04-28 | Telegram over WhatsApp | Free bot API, no business verification needed |
| 2026-04-28 | SQLAlchemy ORM | Clean migration path from SQLite to Postgres if ever needed |
| 2026-04-28 | Google Calendar | User's primary calendar |
| 2026-04-28 | LiteLLM + Pydantic, no frameworks | LangChain/LangGraph are overkill — agents are independent services sharing a DB, not orchestrated pipelines. Revisit in Phase 4 if coaches need handoffs |
| 2026-04-29 | Monorepo, single repo | Personal project, one git history, simple Docker build |
| 2026-04-29 | All tables upfront (11 total) | Foundation must be solid — schema designed for full vision, built incrementally |
| 2026-04-29 | REST API, no GraphQL | Simplicity first, performance secondary — extend with aggregation endpoints as needed |
| 2026-04-29 | Unified input_sources table | Replaces separate journal/telegram tables — one table, type + metadata JSON for channel-specific fields |
| 2026-04-29 | Synchronous AI extraction on save | 3-5 sec LLM call is natural after hitting save — no polling, no WebSockets needed |
| 2026-04-29 | Tailwind + Shadcn/ui | Utility-first CSS + pre-built components, most popular pairing |
| 2026-04-29 | paper.design for UI mockups | Design UI before building components |
| 2026-04-29 | Single container for prod | FastAPI serves React static files — no nginx, simple Cloud Run deploy |
| 2026-04-29 | No Docker for local dev | Native Makefile commands — faster, simpler for AI agents to run/test |
| 2026-04-29 | CLAUDE.md hierarchy (root + backend + frontend) | AI agents get full onboarding: how to run, test, add features, conventions |
| 2026-04-29 | Makefile as command interface | One entry point for setup, dev, test, lint, format, migrate — agents don't memorize commands |
| 2026-04-29 | ruff + eslint/prettier | Pre-configured linting so AI-written code is always consistent |
| 2026-04-29 | Domain-based backend structure | Each domain (fitness, nutrition, etc.) owns models/service/router/schemas. Domains can read each other, never write to each other. AI layer sits above all. New domains = new folder. |
| 2026-05-05 | Route third-party SaaS integrations through OpenClaw (future) | For agent-driven interactions with Google Calendar, Slack, and similar systems (Phase 5 Calendar Defense and beyond), prefer routing through OpenClaw rather than hand-rolling per-SaaS OAuth + action code. Keeps integration surface uniform and benefits from shared auth/permissioning. Interim integrations (read-only Google Calendar in Phase 3) can stay direct — adopt OpenClaw when we start *writing* to external systems. |
