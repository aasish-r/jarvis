---
name: verify
description: Use after Build's last wave is on main, or when the owner asks to verify a `loop` issue. Proves the feature on staging with journey scripts and Haiku exploration, fixes docs drift, and stops at the ship gate.
---

# Verify

Stage 4 of the loop. Shared rules (layers, status words, gates): [docs/agents/loop.md](../../../docs/agents/loop.md). You are the orchestrator.

Mission folder: `.scratch/missions/<issue>-<slug>/`. Change it only with `node scripts/loop/mission.mjs <command> <dir> …` (`scenario`, `doc`, `stage`, `gate`, `ask`, `summary`, `log`; usage in `scripts/loop/README.md`), which stamps the time and re-renders `mission.html`. "Republish" means the Artifact tool on `<dir>/mission.html` with the SAME file path every time. No Artifact tool: give the owner the absolute path of `mission.html`.

`gh issue ...` needs GraphQL, which cloud sessions lack. There, use REST: `gh api repos/aasish-r/jarvis/issues/<n>/comments`.

## Steps

1. **Wait for staging, then prove the feature is on it.** Watch the latest run: `gh run list --workflow "Deploy Staging" --limit 3`, then `gh run watch <id> --exit-status`. Red: the failure goes back to Build as a task. Do not continue. Green is not enough, since a later docs-only or cancelled push can skip the VM:
   - its **Deploy on VM** step ran (not skipped) for a sha that contains the feature: `git merge-base --is-ancestor <feature-sha> <deployed-sha>`;
   - `curl -s https://staging.jarvis-assist.help/api/health` reports that sha.

   If either fails, `gh workflow run "Deploy Staging" --ref main` and check again.
2. **Journey scripts.** Run it off the owner's machine: `gh workflow run e2e-staging.yml` and read its run, or `make e2e-staging` in a cloud session (see `frontend/e2e/README.md` and `docs/agents/cloud-sessions.md`). Run it locally only if neither works. Or read the `e2e` job of the `Deploy Staging` run for the deployed sha. A run that skipped its journeys counts as not run. Each failure becomes a new Build task.
3. **Exploration.** Group the `explore` scenarios in `mission.json` and dispatch `tester` agents (`subagent_type: "tester"`, `model: "haiku"`) in parallel, about 4 at once, one per group. Each brief holds:
   - the scenarios verbatim, with their ACs;
   - the staging URL;
   - the instruction to write a throwaway Playwright spec that drives its OWN headless browser, using the helper documented in `frontend/e2e/README.md` and `frontend/e2e/explore/README.md`;
   - the instruction to save JPEG screenshots to `.scratch/missions/<issue>-<slug>/evidence/`, named `s<n>-<step>.jpg`;
   - the instruction to report each scenario `pass`, `fail` or `skip`, with evidence paths, notes, and steps to reproduce for every `fail`.

   Testers never edit app code. Say so in the brief. Their conversation state is reset automatically (`resetConversation` in `frontend/e2e/support.ts`). After exploration, confirm the test account holds only seed data: no leftover goals, tasks or pending confirmations.
4. **Keep what is worth keeping.** For each passing explored journey that should not regress, dispatch a Sonnet `implementer` task to turn it into a committed spec under `frontend/e2e/`.
5. **Docs drift.** Run `make docs-drift SINCE=<sha-before-build> MISSION=<dir>`. `MISSION` scopes it to the plan's `owns`, so other sessions' pushes are not reported. It uses the backend's `uv` Python. Where `uv` is missing, run `python3 scripts/docs/check_drift.py --since <sha> --uncovered --paths-from <dir>/mission.json`. For each reported `docs-site/` page, dispatch a Sonnet task to update it to match the code (code wins). A Haiku task checks the result. Record each page with `mission.mjs doc`.
6. **Loop on failures.** Every `fail` goes back to Build as a new task (`/build`), then re-verify. Repeat until every scenario is `pass`, or the owner accepts a known gap. Record the accepted gap in that scenario's `notes`, and mark it `skip`.
7. **Fill the mission** with `mission.mjs`:
   - `scenario <dir> S<n> <status> --notes … --evidence <path>::<caption>` for every scenario;
   - `doc <dir> <page> <status> --change …` for every page;
   - `stage <dir> verify`, `gate <dir> ship pending`;
   - `ask` whether to ship, with your recommendation as `--rec`;
   - `summary` rewritten in plain language: what changed for the owner, what was proven, what gaps remain;
   - `log`.

   Republish. If a command or the renderer exits 1, fix the listed problems and rerun.
8. **Stop at the ship gate.** Tell the owner the page is ready and give its URL. Do not run `/release` yourself. Only the owner's explicit "ship" starts it.
