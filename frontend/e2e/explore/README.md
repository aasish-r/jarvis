# Exploration helper

For tester agents in the Verify stage (`docs/agents/loop.md`, layer 3). You turn a written scenario into a throwaway Playwright spec, run it against staging, and leave screenshots as evidence. Nothing here is committed: the spec lives in the mission folder.

## How to run a scenario

1. Pick your scenario (`S<N>`) and the mission folder, `.scratch/missions/<issue>-<slug>/` (layout: `scripts/loop/README.md`).
2. Copy `template.spec.ts.txt` from this folder to `<missionDir>/explore/s<N>.spec.ts` and edit it.
3. Run it from the repo root:

```
cd frontend && npm run explore -- <spec path> --mission <missionDir>
```

or `make e2e-explore SPEC=<spec path> MISSION=<missionDir>`. Paths may be relative to the repo root.

Run `make e2e-staging` once first if `frontend/e2e/.auth/state.json` does not exist: it signs in as the test account and seeds baseline data.

## What the runner does

- Reuses the test account's saved sign-in, so you start signed in. Never log in again, and never use another account.
- Runs headless in its own Playwright process, so its own browser. Parallel agents never share one. Give each agent its own `s<N>`.
- Targets staging (`E2E_BASE_URL`, default `https://staging.jarvis-assist.help`). It refuses the production host.
- Viewport 1280x800, one worker, no retries, 120 s per test.
- After every spec, pass or fail, resets the shared account's conversation (`resetConversation` in `../support.ts`): it rejects every pending confirmation and clears the thread. It never deletes data, so what you create is still yours to clean up.

## Writing the spec

- Import only from `../../../../frontend/e2e/explore/helpers` (that is the path from `<missionDir>/explore/`). It re-exports `test` and `expect` and adds `shot` and `authHeaders`.
- `shot(page, "after-save")` writes a JPEG (quality 60) to `<missionDir>/evidence/s<N>-after-save.jpg`. Take one at the start, after each meaningful step, and on the final state. Use short hyphenated step names.
- Use role and text locators (`getByRole`, `getByText`, `getByPlaceholder`). No CSS classes and no fixed sleeps: assert, and Playwright waits.
- Try the edges: empty input, long text, repeat the action, reload and check it persisted.

## Leave the account clean

The test account is shared with the journeys and other testers. What you leave behind breaks their next run (a leftover Assistant view or confirmation takes over the home screen).

- Never leave a pending confirmation. If a scenario stages one, approve or reject it before the spec ends.
- Never ask the Assistant to delete things.
- Put a unique token in any title you create, and delete what you create through the API in a `finally` block, so a failed or timed-out step still cleans up. The doc comment on `authHeaders()` in `helpers.ts` has the pattern; use the `request` fixture, which already targets staging.
- The conversation is reset for you after each spec; created data is not.
- Do not change the account's password or delete seed data (`E2E seed goal`, `E2E seed task`).

## Reporting

Report each scenario as `pass`, `fail` or `skip` with the screenshot paths. For a `fail`, give the steps to reproduce and what you saw versus what you expected. The spec's console output is the raw result; the failing screenshot also lands in `<missionDir>/explore/.results-s<N>/`.
