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

## Components

Each component gets its own spec → plan → build cycle.

| # | Component | Description | Status | Depends On |
|---|-----------|-------------|--------|------------|
| 1 | **Foundation** | Project scaffolding, auth, DB models, LLM abstraction, API skeleton, Docker | `not started` | — |
| 2 | **Goal Tracker** | Set goals, track progress, milestones | `not started` | 1 |
| 3 | **Task Manager** | Capture todos, prioritize, link to goals, clear reasoning for priority | `not started` | 1, 2 |
| 4 | **Daily Planner** | Plan days from goals + Google Calendar, pacing/rest logic, birthdays | `not started` | 1, 2, 3 |
| 5 | **Journal & Diary** | Daily entries, AI reflection questions, feedback loop into planner | `not started` | 1 |
| 6 | **Telegram Bot** | Quick capture ("call amma", "bike service"), natural language → tasks/notes | `not started` | 1, 3 |
| 7 | **Encouragement Engine** | Streaks (with rest days), progress viz, motivational nudges, saved insights | `not started` | 1, 2, 5 |
| 8 | **Specialized Coaches** | Fitness, focus, etc. — life coach delegates to domain experts | `not started` | 1, 2, 7 |
| 9 | **Chat Interface** | Conversational AI on the web dashboard for journaling and planning | `not started` | 1, 5 |

---

## Build Order (recommended)

```
Phase 1: Foundation
  └─ Project setup, auth, DB (all domains), LLM layer, API skeleton, React shell, Docker

Phase 2: MVP (smallest Jarvis you'd use nightly)
  ├─ Goals — set goals so Jarvis knows what you care about
  ├─ Journal — evening entry, free-form writing
  ├─ AI Extraction — parse journal → tasks, activities, mood, fitness (act-then-confirm)
  ├─ Progress Dashboard — metrics, consistency viz, trends
  └─ Weekly Summary — AI-generated "here's how your week went" report with patterns

Phase 3: Active Coaching
  ├─ Task Manager — prioritize, link to goals, AI reasoning for priority
  ├─ Telegram Bot — quick capture + day re-plan confirmations (core to planner)
  └─ Daily Planner — plan days from goals + Google Calendar, GPS rerouting

Phase 4: Depth
  ├─ Encouragement Engine — forgiving streaks, progress metrics, nudges
  ├─ Chat Interface — conversational AI on dashboard for journaling
  ├─ Voice Input — voice-to-journal for lower friction capture
  └─ Specialized Coaches — fitness, mental fitness, etc.
```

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
