---
name: verify
description: Use after Build's last wave is on main, or when the owner asks to verify a `loop` issue. Proves the feature on staging with journey scripts and Haiku exploration, fixes docs drift, and stops at the ship gate.
---

# Verify

Stage 4 of the loop. Shared rules (layers, status words, gates): [docs/agents/loop.md](../../../docs/agents/loop.md). You are the orchestrator.

Mission folder: `.scratch/missions/<issue>-<slug>/`. "Republish" means: `node scripts/loop/render_mission.mjs <dir>`, then the Artifact tool on `<dir>/mission.html` with the SAME file path every time. No Artifact tool: give the owner the absolute path of `mission.html`.

`gh issue ...` needs GraphQL, which cloud sessions lack. There, use REST: `gh api repos/aasish-r/jarvis/issues/<n>/comments`.

## Steps

1. **Wait for staging.** Find the run for the pushed commit and watch it:
   `gh run list --workflow "Deploy Staging" --commit <sha>`, then `gh run watch <id> --exit-status`.
   Red: the failure goes back to Build as a task. Do not continue.
2. **Journey scripts.** Run `make e2e-staging` (see `frontend/e2e/README.md`). Each failure becomes a new Build task.
3. **Exploration.** Group the `explore` scenarios in `mission.json` and dispatch `tester` agents (`subagent_type: "tester"`, `model: "haiku"`) in parallel, about 4 at once, one per group. Each brief holds:
   - the scenarios verbatim, with their ACs;
   - the staging URL;
   - the instruction to write a throwaway Playwright spec that drives its OWN headless browser, using the helper documented in `frontend/e2e/README.md`;
   - the instruction to save JPEG screenshots to `.scratch/missions/<issue>-<slug>/evidence/`, named `s<n>-<step>.jpg`;
   - the instruction to report each scenario `pass`, `fail` or `skip`, with evidence paths, notes, and steps to reproduce for every `fail`.

   Testers never edit app code. Say so in the brief.
4. **Keep what is worth keeping.** For each passing explored journey that should not regress, dispatch a Sonnet `implementer` task to turn it into a committed spec under `frontend/e2e/`.
5. **Docs drift.** Run `make docs-drift SINCE=<sha-before-build>`. It uses the backend's `uv` Python. Where `uv` is missing, run `python3 scripts/docs/check_drift.py --since <sha> --uncovered`. For each reported `docs-site/` page, dispatch a Sonnet task to update it to match the code (code wins). A Haiku task checks the result. Record each page in `docs`.
6. **Loop on failures.** Every `fail` goes back to Build as a new task (`/build`), then re-verify. Repeat until every scenario is `pass`, or the owner accepts a known gap. Record the accepted gap in that scenario's `notes`, and mark it `skip`.
7. **Fill the mission.** In `mission.json`:
   - `tests.scenarios`: `status`, `evidence`, `notes` for every scenario;
   - `docs`: one entry per page;
   - `stage: "verify"`, `gates.ship: "pending"`;
   - a `needs_owner` item asking whether to ship, with your recommendation;
   - `summary` rewritten in plain language: what changed for the owner, what was proven, what gaps remain;
   - a `log` entry.

   Render and republish. If the renderer exits 1, fix the listed problems and rerun.
8. **Stop at the ship gate.** Tell the owner the page is ready and give its URL. Do not run `/ship` yourself. Only the owner's explicit "ship" starts it.
