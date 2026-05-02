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
| **Phase 3: Active Coaching** | `not started` | Task manager, Telegram bot, daily planner |
| **Phase 4: Depth** | `not started` | Encouragement, chat, voice, specialized coaches |
| **Phase 5: Hardening + Intelligence** | `not started` | Password reset, account recovery, AI feedback loop |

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

Phase 4: Depth
  ├─ Encouragement Engine — forgiving streaks, progress metrics, nudges
  ├─ Chat Interface — conversational AI on dashboard for journaling
  ├─ Voice Input — voice-to-journal for lower friction capture
  ├─ Specialized Coaches — fitness, mental fitness, etc.
  └─ [deferred from Phase 2] Journal conversational rail search

Phase 5: Hardening + Intelligence
  ├─ Password Reset — email-based reset flow, token table, account recovery
  │  (requires: email delivery infra — first user of it in the project)
  ├─ AI Feedback Loop — feed task outcome signals into prompts for smarter suggestions
  │  (requires: task_events history from Phase 3)
  ├─ User Memory — per-user preference store for AI personalization
  │  (task difficulty perception, energy patterns, drudgery tolerance, scheduling style)
  │  Research: embedding-based memory vs structured preference table vs hybrid
  ├─ Intelligent Scheduling — AI learns from outcomes to improve time estimates,
  │  task distribution, and drudgery balancing across days/weeks
  └─ Cron Infrastructure — proper scheduled job support (APScheduler or Cloud Run cron)
     (Phase 3 piggybacks goal decomposition on weekly summary trigger as interim)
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
