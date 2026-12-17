# Jarvis

Personal life-management product. A conversation with an assistant is the primary interface: it answers questions and performs actions across the modules it exposes (`backend/app/ai/capabilities/coverage.py` is the coverage contract; update it when a domain gains or loses a surface). Domain vocabulary lives in `GLOSSARY.md`; architecture in `docs/architecture.md`.

**Goal.** Every yes takes something from something else you want. Jarvis shows you what, while you can still change it. This is the direction, not a description of today's app; see [`docs/vision/README.md`](docs/vision/README.md).

## Commands

| Task | Command |
| --- | --- |
| Setup | `make setup` |
| Dev (backend + frontend) | `make dev` |
| Backend tests | `make test-backend` |
| Frontend tests | `make test-frontend` |
| Lint (backend + frontend) | `make lint` |
| Frontend typecheck | `make typecheck` |
| Format | `make format` |
| Migrations | `make db-migrate` / `make db-reset` |
| Repo map | `make map` |
| E2E against staging | `make e2e-staging`; one exploration spec: `make e2e-explore SPEC=… MISSION=…` |
| Docs site | `make docs-dev` / `make docs-build`; `make docs-check`; `make docs-drift SINCE=<sha>` |
| Harness tests (loop + hooks) | `make test-harness` |

Node 24 (`.nvmrc`); Python 3.12 (`.python-version`). The `Makefile` is the source of truth for these targets; deploy targets live there too.

## Where things live

| Area | Path | What goes there |
| --- | --- | --- |
| Backend domain | `backend/app/domains/<domain>/` | One slice of behavior; its `README.md` is the living record. Index: `backend/app/domains/README.md`. |
| AI capability | `backend/app/ai/capabilities/<namespace>.py` | A new tool/capability the Assistant can call. |
| Core seams | `backend/app/core/` | Shared seams: db, effects, pending actions, owner scoping, scheduler, time. |
| Assistant trust | `backend/app/ai/trust.py` | Trust/approval policy for Assistant actions. |
| Frontend page | `frontend/src/pages/<Name>.tsx` | One route screen per URL, wired in `frontend/src/App.tsx`. |
| Frontend view component | `frontend/src/viewComponents/` | Components the Assistant renders from structured output (`registry.ts`). |
| Frontend shared component | `frontend/src/components/` | Feature components composed from `ui/` primitives. |
| Frontend design system | `frontend/src/ui/` | The only place styling lives; live source `frontend/src/ui/README.md`. |
| Frontend data | `frontend/src/hooks/`, `frontend/src/api/`, `frontend/src/types/` | Queries/mutations plus per-domain API clients and types. |
| Frontend layer map | `frontend/README.md` | Read before adding frontend code. |
| Mobile (Android) | `mobile/android-wellbeing-app/` | Native client; index `mobile/README.md`. See the Mobile section. |

## Mobile (Android)

Native client at `mobile/android-wellbeing-app/` (package `com.jarvis.wellbeing`); start from `mobile/README.md` and the app's `README.md`.

- Layout: `src/main/kotlin` (app), `src/test/kotlin` (JVM/Robolectric unit tests), `src/androidTest/kotlin` (Compose UI tests).
- Build: `cd mobile/android-wellbeing-app && ./build.sh` — writes `build/jarvis-wellbeing.apk`.
- Unit tests: `cd mobile/android-wellbeing-app && .gradle/gradle-8.11.1/bin/gradle -p . testDebugUnitTest` (run `./build.sh` once first to fetch Gradle).
- Instrumented tests (device/emulator): `cd mobile/android-wellbeing-app && .gradle/gradle-8.11.1/bin/gradle -p . connectedDebugAndroidTest`.

Requires `ANDROID_HOME` with platform `android-36` and JDK 17+.

## Rules

- **The goal is the first test**: before shaping a feature, ask whether it helps someone see what a yes would take from something else they want (`docs/vision/README.md`, last section).
- **Powerful but simple**: the product gets more powerful by making a few primitives do more, never by adding modes, screens, nouns or confirmations. A capability should ride on an action the user already takes on the object; when a flow needs a second surface to explain the first, a parallel control for an action that already exists, or a step to record something the model could derive, fix the model instead of the UI. If two affordances do the same job, delete one.
- **Feature work**: every enhancement runs the build loop (`docs/agents/loop.md`), starting with `/shape`. Bug fixes skip Shape and Plan (`/diagnosing-bugs`, `/production-debug`) but still finish with Verify.
- **Debugging**: `/diagnosing-bugs` for the hard or intermittent ones; `/production-debug` for anything on the live production instance (Azure VM; the GCP VM is staging only) — pull real logs and data, never guess from local code.
- **Design system**: build all frontend UI from `frontend/src/ui` (see its `README.md`). Lint enforces the palette, type sizes, radius/shadow, and colour literals in class strings; colour values outside class strings come from the `frontend/src/ui` tokens.
- **Before every commit**: run backend ruff check + format and frontend lint; fix all errors.
- **Domain behavior**: `backend/app/domains/<domain>/README.md` is the living record of what that domain does. Read it before changing a domain and update it when behavior changes.
- **Generated trees**: `.worktrees/**`, `.scratch/**`, `.playwright-mcp/**`, `**/build/**`, and `**/__pycache__/**` hold throwaway copies or generated output — never authoritative code or prior art. The one exception is `.claude/skills/build/`, the Build skill. Search with `rg` or the grep tool (both honour `.gitignore`) rather than `grep -r`/`find`.

## Agent skills

Skills live in `.claude/skills/`; agent roles in `.claude/agents/`.

### The build loop

`docs/agents/loop.md` is the contract: Shape → Plan → Build → Verify → Ship, with an owner gate after Shape, Plan and Verify. Each stage is one skill:

| Skill | Stage |
| --- | --- |
| `/shape` | Interview the owner, challenge the idea, write the brief and acceptance criteria on a `loop` issue, publish the mission page. |
| `/plan` | Split the brief into owned tasks in waves, route models and runners, write the test plan; `scripts/loop/check_plan.mjs` checks it. |
| `/build` | Land Wave 0, dispatch each wave, merge in dependency order, `/code-review`, push `main` once per wave. |
| `/verify` | Wait for staging, run journey specs and `tester` exploration, fix docs drift, report on the mission page. |
| `/release` | Owner-only: tag the release, watch `Deploy Production`, close the issue. |

Other skills: `/diagnosing-bugs`, `/production-debug`, `/tdd`, `/domain-modeling`.

### Agent roles

| Role | Model | Use for |
| --- | --- | --- |
| `implementer` | sonnet | A well-specified task: owns only its listed files, behaviour tests at module boundaries, updates the domain README. |
| `architect` | opus | Contracts, migrations, auth, cross-domain and hard tasks. |
| `lead` | sonnet | A workstream of 3+ tasks: runs workers, integrates one branch. |
| `chores` | haiku | Exact-spec mechanical work. |
| `tester` | haiku | Runs written scenarios against staging in its own headless browser; never edits app code. |

Model routing, runners and nesting: `docs/agents/subagents.md`. **All delegated work runs in the cloud by default, loop or not** (as cloud sessions started as one-shot `RemoteTrigger` routines, `docs/agents/subagents.md` › Starting a cloud session, loop task or not; `Agent` with `isolation: "remote"` can quietly fall back to a local worktree). Run locally only when a task needs local-only access, and say why.

### Issue tracker

Issues live as GitHub issues in this repo, driven by the `gh` CLI. Each loop feature is one issue labelled `loop`. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical triage roles map to same-named labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Living behavior records are the per-domain READMEs (`backend/app/domains/<domain>/README.md`); durable decisions are `GLOSSARY.md` + `docs/adr/`. See `docs/agents/domain.md`.

### Routing

A feature, enhancement or behaviour change → `/shape`. A bug → `/diagnosing-bugs`, or `/production-debug` on the live instance. Requirements, plans and decisions live on the `loop` issue and the mission page, not as dated repo docs.

### Cloud sessions

Claude Code cloud sessions install dependencies through a `SessionStart` hook (`scripts/cloud-setup.sh`, a no-op locally). Setup, network, known test exclusions and push rules: `docs/agents/cloud-sessions.md`.

### Subagents

Subagents inherit the session model unless the dispatch or the role sets one; routing and model aliases are in `docs/agents/subagents.md`.
