# Jarvis — Architecture

## System Overview

```
                    ┌─────────────┐
                    │  Telegram    │
                    │    Bot       │
                    └──────┬──────┘
                           │ natural language input
                           ▼
┌──────────┐      ┌──────────────────┐      ┌─────────────┐
│ Journal  │─────▶│  AI Extraction   │─────▶│   Tasks     │
│ (write)  │      │  Engine          │      │  (1-5 prio) │
└──────────┘      │                  │      └──────┬──────┘
                  │  - parse text    │             │
                  │  - detect intent │             ▼
                  │  - extract data  │      ┌─────────────┐
                  │                  │─────▶│   Goals     │
                  └────────┬─────┬──┘      │  (progress) │
                           │     │         └──────┬──────┘
              ┌────────────┘     └──────┐         │
              ▼                         ▼         │
     ┌────────────────┐    ┌──────────────┐       │
     │ Core Domains   │    │  Generic     │       │
     │ - Phys Fitness │    │  Events      │       │
     │ - Nutrition    │    │  (JSON)      │       │
     │ - Sleep        │    └──────────────┘       │
     │ - Mental Fit   │                           │
     └───────┬────────┘                           │
             │                                    │
             ▼                                    ▼
     ┌──────────────────────────────────────────────┐
     │           Progress Dashboard                  │
     │  - domain metrics    - weekly summary         │
     │  - consistency viz   - pattern detection      │
     │  - trend charts      - coaching nudges        │
     └──────────────────────────────────────────────┘
                           │
                           ▼
                  ┌─────────────────┐
                  │  Daily Planner  │◀──── Google Calendar
                  │  (GPS model)   │
                  └─────────────────┘
```

## AI Stack
- **LLM abstraction:** LiteLLM (provider-agnostic — DeepSeek, OpenAI, local models via one interface)
- **Structured outputs:** Pydantic (validates LLM responses, native to FastAPI)
- **Agent orchestration:** None — each "agent" is a Python service class with its own prompts and Pydantic output models. Simple, debuggable, no framework magic. Revisit LangGraph in Phase 4 if coaches need mid-conversation handoffs.

## Two AI Systems

Jarvis has two distinct AI subsystems that go through the same LLM abstraction layer but serve different purposes:

### 1. AI Extraction Engine (understanding)
Converts unstructured text → structured data. Runs when journal entries are saved or Telegram messages arrive.

**Inputs:** Raw text (journal entry, Telegram message)
**Outputs:**

| Output type | Destination | Example |
|-------------|-------------|---------|
| `task` | Task Manager | "call electrician" → task with priority 3 |
| `goal_progress` | Goals | "ran 5k today" → updates running goal |
| `physical_fitness` | Core domain table | "gym for 1hr, squats and bench" → workout log |
| `nutrition` | Core domain table | "had pizza for dinner" → meal log |
| `sleep` | Core domain table | "slept at 2am" → sleep record |
| `mental_fitness` | Core domain table | "meditated 20 min, felt calm" → mental fitness log |
| `generic_event` | Generic events | "met Rahul for coffee" → social event |
| `pattern_insight` | Progress Dashboard | "you skip gym after late nights" → stored insight |

**Mode:** Act-then-confirm (Phase 1), autonomous behind feature flag (Phase 2)

### 2. Daily Planner AI (reasoning)
Given goals, tasks, priorities, calendar, and history — produces a daily plan. Runs on demand or when disruptions need rerouting.

**Inputs:** Goals, tasks (with priorities), Google Calendar events, core domain history, user preferences (push level, rest day config)
**Outputs:** Time-blocked daily plan, rescheduling suggestions (confirmed via Telegram)

## Data Flow

```
User writes naturally (Journal / Telegram)
  │
  ▼
AI Extraction Engine
  │
  ├─▶ Tasks table (with priority 1-5)
  ├─▶ Goal progress updates
  ├─▶ Core domain logs (fitness, nutrition, sleep, mental)
  ├─▶ Generic events
  └─▶ Pattern insights
        │
        ▼
Progress Dashboard ◀── aggregates all domain data
        │
        ▼
Weekly Summary (AI-generated, pattern detection)

Daily Planner AI (separate)
  │
  ├── reads: Goals, Tasks, Calendar, History, User prefs
  └── writes: Daily plan, rescheduling proposals
```

## Component Interfaces

### Input Layer
- **Journal UI** → saves entry → triggers AI Extraction
- **Telegram Bot** → receives message → triggers AI Extraction
- **Chat Interface** (Phase 4) → conversational input → triggers AI Extraction
- **Voice Input** (Phase 4) → speech-to-text → triggers AI Extraction

### Processing Layer
- **AI Extraction Engine** → writes to data layer via internal APIs
- **Daily Planner AI** → reads from data layer, writes plans
- **Encouragement Engine** (Phase 4) → reads from data layer, generates nudges

### Data Layer (all user-scoped, 11 tables)
- `users` — accounts, preferences, profile
- `input_sources` — unified input table (journal, telegram, chat, voice)
- `goals` — user goals with progress tracking
- `tasks` — todos with 1-5 priority
- `physical_fitness_logs` — workouts, weight, PRs
- `nutrition_logs` — meals, water, cheat meals
- `sleep_logs` — bed/wake times, quality, naps
- `mental_fitness_logs` — focus, mood, meditation, energy
- `generic_events` — everything else (JSON payload)
- `ai_audit_logs` — what Jarvis did, what user changed
- `alembic_version` — migration tracking

### Presentation Layer
- **Progress Dashboard** → reads all domain data, renders metrics/charts
- **Weekly Summary** → AI aggregation of the week's data
- **Daily Plan View** → today's time-blocked plan
