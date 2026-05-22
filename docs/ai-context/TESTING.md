# Testing & Validation

## Unit Tests

| Layer | Framework | Location | Run |
|-------|-----------|----------|-----|
| Backend | pytest + pytest-asyncio | `backend/tests/` | `make test-backend` |
| Frontend | Vitest + React Testing Library | `frontend/src/__tests__/` | `make test-frontend` |

- Backend tests use in-memory SQLite (`sqlite:///:memory:`)
- Frontend tests use jsdom (not real browser)
- Run all: `make test`

## Post-Change Validation (`/validate`)

An AI-native validation system that verifies the app works *as a user experiences it* after code changes. Unlike unit tests (which verify code contracts), `/validate` exercises real user flows end-to-end: login, navigate, click, verify DB state, check for log errors.

### When to Validate

| Situation | Action |
|-----------|--------|
| Changed a service function | `/validate` (auto-detects affected flows) |
| Changed frontend component | `/validate` (checks UI renders + API still works) |
| After a migration | `/validate --all` (schema changes can affect anything) |
| Post-deploy smoke test | `/validate --prod` |
| Specific concern | `/validate --flows tasks,nutrition` |

### Quick Reference

```bash
# Auto-detect what changed and validate those flows
/validate

# Validate specific flows
/validate --flows auth,tasks

# Validate everything (slow but thorough)
/validate --all

# Validate production after deploy
/validate --prod
```

### Validation CLI Tools

Available for ad-hoc checks during development:

```bash
# Get a JWT token for the test user
python scripts/validate/auth.py              # local
python scripts/validate/auth.py --prod       # production

# Query DB with user-scoping (JSON output)
python scripts/validate/db.py tasks --user-email aasish@test.com --limit 5
python scripts/validate/db.py --list         # show all tables + aliases
python scripts/validate/db.py meals --count  # row count

# Search/filter application logs
python scripts/validate/logs.py --since 5m --errors-only
python scripts/validate/logs.py --request-id abc123f
python scripts/validate/logs.py --grep "nutrition" --tail 20 --json

# Detect which flows are affected by current changes
python scripts/validate/detect_changes.py --json
python scripts/validate/detect_changes.py --ref main
```

### How Change Detection Works

1. `git diff` identifies changed files
2. For Python/TypeScript: LSP traces call hierarchy up to router endpoints
3. Router endpoints mapped to flows via `scripts/validate/flows.json`
4. Fallback: file-path heuristics (e.g., `backend/app/domains/tasks/` → tasks flow)
5. Global-impact files (`main.py`, `config.py`, `App.tsx`, `client.ts`, migrations) trigger all flows

### Flow Registry

Defined in `scripts/validate/flows.json`. Each flow specifies:
- `files` — source paths that belong to this flow (for change detection)
- `endpoints` — API routes to validate
- `ui_paths` — frontend routes to visit in browser
- `checks.api` — API assertions (status codes, response shapes)
- `checks.ui` — UI assertions (renders, interactions, no console errors)
- `checks.state` — DB/log assertions (records created, no errors)

Current flows: auth, tasks, capture, nutrition, fitness, wellbeing, telegram, journal, goals, widgets, settings

### Subagent Architecture

`/validate` dispatches up to 3 parallel subagents per affected flow:

| Agent | Tools Used | Checks |
|-------|-----------|--------|
| API agent | `curl` via Bash | Endpoint status codes, response shapes, CRUD round-trips |
| UI agent | chrome-devtools MCP | Page renders, no console errors, no failed network requests, interactions work |
| State agent | `db.py` + `logs.py` | Expected DB records exist, no ERROR/CRITICAL in logs during validation window |

### Prerequisites

- **Dev server**: `make dev` must be running (for local validation)
- **Chrome remote debugging** (for UI checks only): `open -a "Google Chrome" --args --remote-debugging-port=9222`
- **Test credentials**: `.env.test.local` must exist with `JARVIS_TEST_EMAIL` and `JARVIS_TEST_PASSWORD`
- **Logs**: Application writes to `data/logs/jarvis.log` (auto-created on first request)

UI validation degrades gracefully — if Chrome isn't available, UI checks are skipped and API + state checks still run.

### Interpreting Results

- **All pass**: One-line summary with counts
- **Failure**: Shows which flow failed, which check, relevant log lines, screenshot path (if UI), and DB state
- **Errors in logs**: Even if API returned 200, log errors during the validation window are flagged — they may indicate swallowed exceptions

### Extending with New Flows

When adding a new domain:
1. Add entry to `scripts/validate/flows.json` with files, endpoints, ui_paths, and checks
2. The `/validate` skill auto-discovers it — no other changes needed

### Test User

All validation runs as a **dedicated test user** (creds in `.env.test.local`). This isolates validation data from your real account. The test user is:
- Created automatically on first `/validate` run if it doesn't exist
- Used for all API calls and browser login
- Its data can be freely created/mutated without cleanup
