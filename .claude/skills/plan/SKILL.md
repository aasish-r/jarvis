---
name: plan
description: 'Use after the owner approves a feature brief, or when asked to plan a `loop` issue ("plan #123"). Input is the issue number. Turns the approved brief into tasks, waves and a test plan that smaller models can run in parallel without colliding.'
---

# Plan

Stage 2 of the build loop. The task format, waves, hot files, model and runner routing tables, sizes and status words are in `docs/agents/loop.md` ("2. Plan"). Follow them exactly; do not restate them here. Push back on a brief that is ambiguous or too big instead of papering over it. Anything still a product question goes back to the owner.

1. **Read the record.** `gh issue view <n> --comments` (REST fallback: `gh api repos/aasish-r/jarvis/issues/<n>`) and `.scratch/missions/<n>-<slug>/mission.json`. If `gates.brief` is not `approved`, stop and tell the owner; do not plan.
2. **Read the code the plan touches**: domain READMEs, existing files the tasks will change, `coverage.py` if a capability changes. Code beats docs.
3. **Write the tasks** in the exact `### T3 · Title` format from loop.md (`wave`, `model`, `runner`, `depends`, `owns`, `done when`).
   - S: one task list, no waves in the issue (in `mission.json` still put the tasks in wave 1).
   - M/L: waves. Wave 0 is shared contracts (types, API shapes, migrations, capability signatures) landing on `main` first. At most about 4 tasks per wave.
   - Hot files (listed in loop.md): assign each to Wave 0 or to one integration task. Never share one.
   - Route model and runner per loop.md: the cheapest model that gets it right, and **`cloud` by default**. Pick `local` only when the task needs local-only access (staging SSH, the Android SDK, the owner's browser or credentials, live back-and-forth), and write that reason as `- local because: …` in the task block and `local_because` in `mission.json`. Size, speed and convenience are not reasons.
   - A task under a `lead:<name>` runner also gets `lead: <name>` in `mission.json`.
   - `owns` lists every file the task may create or change, tests included. `done when` names the ACs and the command that proves them.
   - State the outcome ("notes refetch on every open"), not the exact edit. The agent may know a better edit than you.
   - When an AC rests on cross-cutting infra (Effects, caching, SSE, background jobs), the task names the real trigger path (which client, tab or job causes the change) and its test drives that path end to end. A test that calls the invalidation itself proves nothing.
   - A journey-script task may run in the same wave as the code it checks, written against the ACs' accessible names.
4. **Write the test plan.** Scenarios `S1 → AC1`, each with a layer (`unit` / `script` / `explore`), all `pending`. Every AC has at least one scenario. Fewer, sharper scenarios beat many.
5. **Update `mission.json`**: write `plan.waves[].tasks[]` (id, title, model, runner, depends, owns, done_when, status `pending`) and `tests.scenarios` into it, then the rest with `node scripts/loop/mission.mjs` (`stage <dir> plan`, `gate <dir> plan pending`, `summary` rewritten in plain language, `ask` for the approval, `log`). Then run:
   `node scripts/loop/check_plan.mjs .scratch/missions/<n>-<slug>`
   It fails on overlapping `owns` within a wave (`**` globs count as prefixes), missing task fields, a `local` task without `local_because`, or a dependency on a same-or-later wave. Fix the plan until it passes. Do not argue with it.
6. **Publish.** Post the plan and test plan to the issue (edit the body or comment). Render with `node scripts/loop/render_mission.mjs .scratch/missions/<n>-<slug>` (`mission.mjs` already does after each change) and republish `mission.html` with the Artifact tool, passing the same file path as before so the URL is unchanged.
7. **Stop at the gate.** Ask the owner to approve the plan. Do not start Build until they explicitly do. On approval run `mission.mjs gate <dir> plan approved`, `clear-ask` and `log`, then republish. Build starts its cloud tasks in that same owner-driven turn.

Write every task so Build can paste it straight into a brief. Each brief must stand alone: issue number, the task block, owned files, the ACs, commands to run and how to report. Cloud agents never see this conversation.

Next stage: `/build`.
