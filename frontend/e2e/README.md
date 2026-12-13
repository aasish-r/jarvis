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

## The account's day

The web app takes "today" from the browser's clock; the server takes it from the account's timezone. Both configs run the browser (`timezoneId`) and the specs' own date math (`TZ`) in `ACCOUNT_TIMEZONE` (`e2e/support.ts`: `E2E_TIMEZONE`, default `Asia/Kolkata`, the test account's zone). Specs compute "today" in plain local time (`new Date()`), or read it from the app, never in UTC. The setup project fails when the account's day is not that zone's day.

## Staging only

The suite creates data, so `playwright.config.ts` (and the exploration config) refuse any host outside the allowlist: `staging.jarvis-assist.help`, `localhost`, `127.0.0.1` and `*.localhost`. Set `E2E_BASE_URL` to point at a local server; production is always refused.

## One shared account

Journeys and every exploration tester sign in as the same staging account. Anything one run leaves behind is what the next run starts from. A leftover Assistant view or pending confirmation takes over the home screen and hides "Today's board", which breaks the sign-in and home journeys.

`resetConversation(request, token)` in `support.ts` keeps the conversation clean: it reads `GET /api/conversation`, rejects every pending action it carries (`POST /api/conversation/pending-actions/{id}/reject`), then clears the thread (`POST /api/conversation/clear`). It never deletes data. It runs:

- in `auth.setup.ts`, after sign-in and before any journey,
- before every conversation journey (`startFromEmptyConversation`),
- in `auth.teardown.ts`, after the journeys,
- after every exploration spec (`afterEach` in `explore/helpers.ts`), pass or fail.

Journeys that talk to Jarvis share that one Conversation, so they run one at a time: they are listed in `CONVERSATION_JOURNEYS` in `playwright.config.ts` (the `conversation` project, one worker, beside the parallel `chromium` project) and each starts from an empty thread (`test.beforeEach(startFromEmptyConversation)`). Run side by side, they read and tap each other's turns, and the model answers with the other journey's messages in its history. A new journey that sends a message to Jarvis goes in that list.

Data a spec creates is not reset for it. Give it a unique name and delete it through the API in a `finally` block (see `authHeaders()` in `explore/helpers.ts`). Never ask the Assistant to delete things, and never delete the seed data.
