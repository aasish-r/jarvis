# Jarvis — Architecture

Jarvis is a personal life-management product whose primary surface is a **Conversation** with a single Assistant that both answers questions and performs actions across every module. Domain vocabulary lives in [`CONTEXT.md`](../CONTEXT.md); durable decisions are recorded in [`docs/adr/`](./adr/).

## System overview

```
                    ┌──────────────────────────────────────────┐
                    │              Frontend (SPA)                │
                    │  Conversation   │  Side Panel              │
                    │  (left rail)    │  Pane  |  Workspace      │
                    └────────┬────────┴──────────┬──────────────┘
                             │ SSE / JSON        │ View Components
                             ▼                   ▲
                    ┌──────────────────────────────────────────┐
                    │           FastAPI backend                 │
                    │                                           │
                    │   Conversation ──▶ Assistant agent loop   │
                    │                       │                   │
                    │                       ▼                   │
                    │              Capability registry          │
                    │        (routing · trust spine · audit)    │
                    │                       │                   │
                    │        ┌──────────────┼──────────────┐    │
                    │        ▼              ▼              ▼    │
                    │   Domains (31)   AI services   Effects    │
                    └────────┬──────────────────────────────────┘
                             ▼
        SQLite (60+ tables, Alembic) · GCS backups · LLM via LiteLLM
```

Async work (notifications, scheduled extractions) runs on the in-process scheduler.

## The Conversation (primary interface)

- **Agent loop** — `backend/app/ai/assistant.py::stream_turn`. Hand-rolled on `LiteLLMClient` (`ai/llm.py`); no agent framework (ADR-0003). Bounded to `MAX_CAPABILITY_STEPS` capability steps per turn, grounded in the user's local time, and guarded against **unbacked write claims**: if a streamed reply claims a write no tool performed, it retracts and corrects (`MAX_CLAIM_CORRECTIONS`).
- **Capability registry** — `backend/app/ai/capabilities/__init__.py::build_default_registry` registers ~55 capabilities across namespaces (`tasks`, `planner`, `goals`, `guidelines`, `settings`, `view`, `assistant`, `fitness`, `nutrition`, `sleep`, `mental`, `ideas`). The contract (`capabilities/contract.py`) defines `PermissionScope` (`read` / `write` / `destructive`), `CapabilityResult`, `UndoSpec`, and `ViewReference`.
- **Routing** — `capabilities/routing.py::CapabilityRouter` deterministically exposes only the namespaces a turn needs, from capability-name tokens and curated synonyms; `always_available` capabilities survive subsetting, and an unmatched turn falls back to the full catalog. One agent, not a specialist swarm (ADR-0002).
- **Trust spine** — `backend/app/ai/trust.py::execute`. `read` runs freely; `write` auto-applies and records an undoable `AssistantAction`; `destructive` is gated by `user_settings.allow_destructive_actions` and staged as a `PendingAction` for explicit approval. Every mutating call is audited (`ai/audit.py`).
- **Turn endpoint** — `POST /api/conversation/turn` → `stream_turn`, persisting the user message, streaming the model, executing capabilities, then persisting the assistant message. SSE event types: `thinking`, `token`, `reset`, `view`, `confirmation`, `data_changed`, `error`, `done`. The frontend consumes SSE with a raw `fetch` reader (`frontend/src/api/conversation.ts`) so it can send the Bearer token; `EventSource` is not used.
- **Persistence** — `domains/conversation/models.py`: `conversations` (one active per user via a partial unique index) and `messages` (role, content, `view_references`). Pending/undo state lives in `domains/assistant_actions/models.py` (`pending_actions`, `assistant_actions`).
- **Approval / undo / view actions** — `/pending-actions/{id}/approve|reject`, `/actions/{id}/undo`, and `/actions/invoke` (an allowlist for actions a rendered View Component may trigger).

The Conversation **bypasses the extraction pipeline** (ADR-0004): it calls typed Capabilities directly and never writes `input_sources`.

## Side Panel and View Components

- The shell (`frontend/src/components/AppShell.tsx`) is a persistent left Conversation plus a right zone. A module route renders the **Workspace** (expanded); the root route renders the **Panel Set**. Opening a Workspace collapses the Conversation to a slim rail but never dismisses it.
- **View Components** are registered in `frontend/src/viewComponents/registry.ts` (14 components: `tasks.*`, `planner.dayPlan/dayCalendar/sessionResolution`, `goals.list`, `guidelines.list`, `ideas.list`, `assistant.confirmation`, `fitness.*`, `nutrition.log`). Each declares whether it renders as a Pane, a Workspace, or both. The backend mirrors the allowlist in `backend/app/ai/capabilities/views.py` (`VIEW_COMPONENTS`, `view.show`).
- A turn that renders a View Component replaces the Panel Set; a turn that renders none leaves it in place. See `CONTEXT.md` for the Pane/Workspace/Panel Set vocabulary.

## Server-declared cache effects (ADR-0005)

Write endpoints declare the resources they made stale as `resource` or `resource:identity` tokens, collected per request via `backend/app/core/effects.py` (`emit_effect` / `drain_effects`). Pure-ASGI `EffectsMiddleware` attaches them as `X-Data-Effects` on non-streaming responses; the streaming `/turn` emits a `data_changed` SSE event after commit instead. The client maps each resource to its React Query keys in `frontend/src/lib/effects.ts` and invalidates via the axios interceptor in `frontend/src/api/client.ts`.

## Domains and data

The backend is 31 vertical slices under `backend/app/domains/`, each with its own models, service, router, and schemas:

`assistant_actions`, `audit`, `comments`, `conversation`, `daily_reflections`, `events`, `fitness`, `foods`, `gcal`, `goals`, `guidelines`, `health`, `health_connect`, `ideas`, `journal`, `learnings`, `limitations`, `mental`, `monthly_reflections`, `notifications`, `nutrition`, `planner`, `profiles`, `progress`, `settings`, `sleep`, `suggestions`, `tasks`, `telegram`, `weekly_summaries`, `wellbeing`.

The data layer is **60+ user-scoped tables** built by **Alembic migrations** (`backend/alembic/versions/`). Cross-cutting infrastructure lives in `backend/app/core/` (database, auth, effects, logging, scheduler, pending actions, time). Each domain keeps its own README describing current behavior; see `backend/app/domains/planner/README.md` for the pattern.

## AI stack

- **LLM abstraction:** LiteLLM (`backend/app/ai/llm.py`), used both for structured outputs and for streaming tool calls. Model aliases `extraction_model` / `planning_model` / `simple_model` all default to `llm_model` (`backend/app/config.py`).
- **Structured outputs:** Pydantic models validated at the boundary; repair retries in the client.
- **Orchestration:** none beyond the hand-rolled loop — no LangGraph or framework magic. Revisit only if orchestration becomes a genuinely graph-shaped, durable workflow (ADR-0003).
- **AI services:** the legacy `ExtractionEngine` (`ai/extraction.py`) and the still-used `DayPlanner` (`ai/day_planner.py`, invoked by both the planner domain and the `planner.plan_day` capability), plus the feedback→learning extractor.

## Input surfaces

| Surface | Status | Path |
| --- | --- | --- |
| Conversation (web) | Primary, shipped | `domains/conversation/`, `ai/assistant.py` |
| Journal | Active; still uses the legacy extraction path | `domains/journal/service.py` |
| Telegram | Active; legacy extraction path; slated to retire (ADR-0001) | `domains/telegram/inbound.py` |
| Android wellbeing app | Shipped (App Distribution / Play AAB) | `mobile/android-wellbeing-app/` |
| Chrome extension | Shipped (MV3, sideload) | `extension/` |
| Health Connect (Android) | Active | `domains/health_connect/` |
| Notifications | Active: web push + FCM + Telegram | `domains/notifications/` |

`input_sources` (`core/models.py`) is a capture table for Journal and Telegram only.

## Deployment and CI/CD

- **Target:** a GCP `e2-micro` VM running a Docker container under **systemd** (`deploy/vm/jarvis.service`), reverse-proxied by **Caddy** with automatic TLS (`deploy/vm/Caddyfile.tmpl`, `jarvis-assist.help`). SQLite lives on a separate persistent disk (`/data/jarvis.db`), backed up daily to GCS; secrets are held in GCP Secret Manager.
- **Image:** multi-stage `Dockerfile` — build the frontend to `static/`, run Python 3.12, `alembic upgrade head && uvicorn`.
- **CI:** `.github/workflows/ci.yml` — path-filtered backend ruff + pytest and frontend lint + test + build.
- **Deploy:** `.github/workflows/deploy.yml` — on main-CI success, build and push to Artifact Registry, restart the VM service over IAP SSH, smoke-test `/api/health`, then prune.
- **Infra:** Terraform under `deploy/terraform/`. Local operations run through `make` targets and `deploy/scripts/`.
- See `docs/runbook/deployment.md` for the operational detail.

## Legacy, being retired

- The **AI Extraction Engine + `input_sources`** path serves Journal and Telegram only; new work should use Capabilities.
- The **Companion Rail** (`frontend/src/widgets/`, `components/CompanionRail.tsx`) is superseded by the Conversation and Side Panel.
