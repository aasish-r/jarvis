# End-to-end tests

Playwright tests that drive the real app on staging. Two kinds live here:

- **Journeys** (`journeys/*.journey.ts`): committed specs that prove the main paths still work. Config: `../playwright.config.ts`.
- **Exploration** (`explore/`): throwaway specs a `tester` agent writes in the Verify stage. Start at [`explore/README.md`](explore/README.md).

## Running the journeys

From the repo root:

```bash
make e2e-staging
```

That runs `npx playwright test` in `frontend/`. The `setup` project (`auth.setup.ts`) signs in through the API, resets the conversation, seeds baseline data (`E2E seed goal`, `E2E seed task`, today's journal entry) and saves the session to `e2e/.auth/state.json`. The journeys reuse it. A `teardown` project (`auth.teardown.ts`) resets the conversation again once they finish. The HTML report lands in `frontend/playwright-report/`.

To list the tests without running them (no server needed, dummy credentials are fine):

```bash
cd frontend && E2E_EMAIL=x@example.com E2E_PASSWORD=x npx playwright test --list
```

## Credentials

The suite reads `E2E_EMAIL` and `E2E_PASSWORD` from:

- `frontend/e2e/.env.e2e.local` (gitignored) when it exists, or
- the environment. CI passes the `E2E_EMAIL` and `E2E_PASSWORD` repo secrets.

Both are written by `scripts/e2e/new-staging-account.mjs`, which registers a fresh staging test account. **Only the owner runs it; agents must not mint credentials.** It refuses any host but staging, never prints the password, and never overwrites an existing `.env.e2e.local`.

## Staging only

The suite creates data, so `playwright.config.ts` (and the exploration config) refuse any host outside the allowlist: `staging.jarvis-assist.help`, `localhost`, `127.0.0.1` and `*.localhost`. Set `E2E_BASE_URL` to point at a local server; production is always refused.

## One shared account

Journeys and every exploration tester sign in as the same staging account. Anything one run leaves behind is what the next run starts from. A leftover Assistant view or pending confirmation takes over the home screen and hides "Today's board", which breaks the sign-in and home journeys.

`resetConversation(request, token)` in `support.ts` keeps the conversation clean: it reads `GET /api/conversation`, rejects every pending action it carries (`POST /api/conversation/pending-actions/{id}/reject`), then clears the thread (`POST /api/conversation/clear`). It never deletes data. It runs:

- in `auth.setup.ts`, after sign-in and before any journey,
- in `auth.teardown.ts`, after the journeys,
- after every exploration spec (`afterEach` in `explore/helpers.ts`), pass or fail.

Data a spec creates is not reset for it. Give it a unique name and delete it through the API in a `finally` block (see `authHeaders()` in `explore/helpers.ts`). Never ask the Assistant to delete things, and never delete the seed data.
