# Cloud sessions (Claude Code on the web)

How a Claude Code cloud session gets a working checkout, and what it can and can't do. Verified in a cloud session on 2026-11-19.

## Needs the owner

1. **Direct pushes to `main` from cloud: allowed.** This doc's own commit was pushed straight to `main` from a cloud session (`git push origin HEAD:main`). If a later session's push is refused, the git proxy is restricting it to the session's `claude/` branch: push that branch and open a PR instead.
2. **Network: tests, lint and typecheck need no change; Playwright e2e needs three extra hosts.** The Default environment ("Limited" network with package managers allowed) covers the tests. For e2e, add these to the environment's allowed domains (claude.ai, environment settings): `staging.jarvis-assist.help`, `cdn.playwright.dev` and `playwright.download.prss.microsoft.com`. Keep **package managers allowed** on, and leave MCP servers allowed if agents use the GitHub tools. Not yet verified in a cloud session: after adding the hosts, run `make e2e-staging` once in a cloud session and fix this doc with what happens.
3. **Secrets: only the staging test account, and only for e2e.** Tests, lint and typecheck need no API keys, so don't add an `LLM_API_KEY` to the cloud environment. To run journeys or `tester` exploration in the cloud, add `E2E_EMAIL` and `E2E_PASSWORD` as environment variables (the values in your gitignored `frontend/e2e/.env.e2e.local`). They are the staging test account only, never production credentials. LLM hosts such as `api.deepseek.com` are blocked, which is what we want. The suite makes no LLM calls either way: `backend/tests/conftest.py` fails any test that reaches litellm (see [Known test exclusions](#known-test-exclusions)).
4. **The hook only runs once it's on `main`.** A session runs the hook from the branch it checks out. Until this change merges, new sessions start without dependencies installed. They can run `CLAUDE_CODE_REMOTE=true bash scripts/cloud-setup.sh` by hand.
5. **Optional, for faster cold starts:** paste this into the environment's *Setup script* field (claude.ai, environment settings). It pre-installs dependencies when the container is built. The hook still runs at session start, but it then has almost nothing to do.
   ```bash
   if [ -d jarvis ]; then (cd jarvis && CLAUDE_CODE_REMOTE=true bash scripts/cloud-setup.sh); fi
   ```

## How a session is set up

`.claude/settings.json` registers a `SessionStart` hook that runs `scripts/cloud-setup.sh`. The script:

- exits at once unless `CLAUDE_CODE_REMOTE=true`, so local sessions (Windows included) are not affected. Git Bash on Windows runs it and it exits with no output;
- puts **Node 24** (`.nvmrc`) on PATH. It uses `/opt/node24` from the cloud image, or falls back to `nvm install 24`. The image's default `node` is 22;
- sets `UV_PYTHON=3.12` (`.python-version`) and runs `uv sync --extra dev --frozen` in `backend/`. `--frozen` matches CI, so `uv.lock` is never rewritten;
- runs `npm ci` in `frontend/`. It installs exactly what `package-lock.json` lists and never rewrites it, which keeps parallel agents from committing lockfile churn;
- installs the pre-commit git hook, as `make setup` does;
- persists `PATH` and `UV_PYTHON` for the session's later shell commands through `$CLAUDE_ENV_FILE`.

Each install is skipped while its inputs are unchanged. A sha256 of the script, the version pin and the manifest plus lockfile is stored in `backend/.venv/.cloud-setup.sha256` and `frontend/node_modules/.cloud-setup.sha256`. Both locations are gitignored, so the hash disappears along with the packages. Timings measured here:

| Run | Time |
| --- | --- |
| Re-run, nothing changed | ~0.2 s |
| Reinstall with warm uv/npm caches | ~10 s |
| Cold `npm ci` | ~55 s |

Once the hook has run, use the normal targets: `make test-backend`, `make test-frontend`, `make lint`, `make typecheck`.

## Playwright e2e in the cloud

`scripts/cloud-setup.sh` installs Playwright's Chromium (stamped by Playwright version, so a re-run is instant). If the download host is blocked it warns and carries on, since tests and lint don't need it. With the hosts and credentials from [Needs the owner](#needs-the-owner) in place, a cloud session runs the same targets as local: `make e2e-staging` (committed journeys) and `make e2e-explore SPEC=… MISSION=…` (tester exploration). The Playwright config still refuses any host except staging and localhost. No-session alternative: `gh workflow run e2e-staging.yml` (GitHub-hosted runner; uses the repository secrets), which also runs as the last job of every green Deploy Staging run.

## Network access

The **Limited** level with package managers allowed covers everything:

| Host | Used for |
| --- | --- |
| `pypi.org`, `files.pythonhosted.org` | `uv sync` |
| `registry.npmjs.org` | `npm ci` |
| `github.com` (via the session git proxy) | clone/push, and the pre-commit hook repos (detect-secrets, ruff-pre-commit, pre-commit-terraform) |
| `raw.githubusercontent.com` | litellm fetches its model-cost map at import time in the app. The tests set `LITELLM_LOCAL_MODEL_COST_MAP=True` and use the bundled copy, so they never contact it |
| `cdn.playwright.dev`, `playwright.download.prss.microsoft.com` | Chromium download for e2e (setup script) |
| `staging.jarvis-assist.help` | the host the e2e journeys and tester exploration drive |
| `nodejs.org` | only for the `nvm install 24` fallback, which the current image doesn't need |

Blocked, which is expected: `api.deepseek.com` and every other LLM provider.

## Results from the cloud (2026-11-19, 4 vCPU)

| Command | Result |
| --- | --- |
| `make test-backend` | **pass**: 4226 passed, 13 skipped, 0 failed (~2 min 30 s), no outbound requests |
| `make test-frontend` | **pass**: 222 files, 1808 tests passed, 0 failed (~65 s) |
| `make lint` | **pass**: ruff check + ruff format clean, eslint + prettier clean, `tsc -b` clean |
| `make typecheck` | **pass** (~10 s) |

The frontend run prints `ECONNREFUSED 127.0.0.1:3000` stack traces to stderr. This is noise from the DOM test environment and fails nothing.

## Known test exclusions

- **13 skipped, by design:** `tests/ai/test_meal_extractor.py::test_live_*` is marked `live_api`. It skips unless the run opts in with `pytest -m live_api`, and then still skips without `LLM_API_KEY`. Never run it in the cloud.
- **No test reaches a real LLM.** An autouse guard in `backend/tests/conftest.py` replaces `litellm.acompletion`, `litellm.completion` and `app.ai.llm.acompletion` for every test not marked `live_api`. A call raises, so nothing leaves the process, and the test then fails at teardown. Production code often swallows LLM errors, so without the teardown check a missed mock would pass silently. To fix a failure, fake the seam the code under test uses: monkeypatch that module's `get_llm_client`, pass `llm=`, or `patch("app.ai.llm.acompletion", ...)` inside the test.
  - Verified 2026-11-19: the backend suite was run the way `make test-backend` runs it (`uv run pytest -n auto --dist loadscope`), with `HTTPS_PROXY` unset and a `socket.getaddrinfo` spy loaded with `-p`. No host was resolved. Before the fix, the same run resolved `api.deepseek.com` from four tests whose LLM path was not mocked, and `raw.githubusercontent.com` at import time. Those four tests now fake the LLM: planner session feedback → learning extraction in `tests/domains/test_session_feedback_router.py`, and the fitness capture food lookup in `tests/domains/test_fitness_capture.py::test_capture_user_declared_meal_kcal_flows_to_suggestion`.
- **Not covered in the cloud:**
  - Android (`mobile/`): there is no `ANDROID_HOME` or Android SDK here. CI's `mobile` job covers it.
  - The `terraform_fmt` pre-commit hook: `terraform` is not installed. The hook fires only when `.tf` files are staged. Agents shouldn't touch `deploy/`; if one must, commit with `SKIP=terraform_fmt`.

## Committing and pushing from a cloud session

1. Before committing, run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`. The pre-commit hook re-runs ruff, detect-secrets and the frontend lint + typecheck when frontend files are staged.
2. Use a conventional commit, ending with the co-author trailer the session gives you.
3. **A loop task session** (one started by `/build` for a task on a `loop` issue) never pushes `main`. Push its own branch (`git push -u origin <branch>`), then comment on the issue: `T<n> done · branch <name> · checks: <what passed>`, or `T<n> blocked · <question>`. The orchestrator merges task branches in dependency order and pushes `main` once per wave (`docs/agents/loop.md`, Merging).
4. **A one-off cloud session outside the loop** (a doc fix, a small chore the owner asked for directly) may push straight to main: rebase on the latest main (`git fetch origin main && git rebase origin/main`), then `git push origin HEAD:main`. A push to `main` runs CI and deploys to staging. If the push is rejected because main moved on, fetch, rebase and push again. Never force-push `main`.
5. Never create `v*` tags: they deploy production. Only `/release`, run by the owner, tags a release.
