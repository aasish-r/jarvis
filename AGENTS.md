# Jarvis

Personal life-management product. A conversation with an assistant is the primary interface: it answers questions and performs actions across every module. Domain vocabulary lives in `CONTEXT.md`; architecture in `docs/architecture.md`.

## Commands

| Task | Command |
| --- | --- |
| Setup | `make setup` |
| Dev (backend + frontend) | `make dev` |
| Backend tests | `cd backend && uv run pytest -v -n auto --dist loadscope` |
| Frontend tests | `cd frontend && npm test -- --run` |
| Lint | `make lint` (backend `uv run ruff check .`; frontend `npm run lint && npm run typecheck`) |
| Format | `make format` (backend `uv run ruff format .`; frontend `npm run format`) |
| Migrations | `make db-migrate` / `make db-reset` |

Node 24 (`.nvmrc`). Deploy targets live in the `Makefile`.

## Rules

- **Feature work**: use `/feature-delivery` for every enhancement or non-production change. It is this repo's main flow.
- **Debugging**: `/diagnosing-bugs` for the hard or intermittent ones; `/production-debug` for anything on the live GCP instance — pull real logs and data, never guess from local code.
- **Design system**: build all frontend UI from `frontend/src/ui` (see its `README.md`). No Tailwind default palette, raw hex/rgba, arbitrary type sizes, or off-system radius/shadow; `npm run lint` enforces this.
- **Before every commit**: run backend ruff check + format and frontend lint; fix all errors.
- **Domain behavior**: `backend/app/domains/<domain>/README.md` is the living record of what that domain does. Read it before changing a domain and update it when behavior changes.

## Agent skills

### Issue tracker

Issues live as GitHub issues in this repo, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical triage roles map to same-named labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Living behavior records are the per-domain READMEs (`backend/app/domains/<domain>/README.md`); durable decisions are `CONTEXT.md` + `docs/adr/`. See `docs/agents/domain.md`.

### Routing

`/ask-matt` maps the skills; `/feature-delivery` is this repo's main flow. Requirements and tickets live on the issue tracker (`/to-spec` → `/to-tickets`), not as dated repo docs. `/wayfinder` is for efforts too big for one session.
