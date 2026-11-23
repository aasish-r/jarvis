---
name: build
description: Use when the owner approves a plan or asks to build a `loop` issue. Dispatches the plan's tasks in waves, merges their branches into main and hands off to /verify. Refuses unless the plan gate is approved.
---

# Build

Stage 3 of the loop. Shared rules (merging, status words, runners, where things live): [docs/agents/loop.md](../../../docs/agents/loop.md). You are the orchestrator. Do the steps below.

Mission folder: `.scratch/missions/<issue>-<slug>/`. Change it only with `node scripts/loop/mission.mjs <command> <dir> …` (`task`, `stage`, `ask`, `log`; usage in `scripts/loop/README.md`), which stamps the time and re-renders `mission.html`. "Republish" means the Artifact tool on `<dir>/mission.html` with the SAME file path every time. No Artifact tool: give the owner the absolute path of `mission.html`.

`gh issue ...` needs GraphQL, which cloud sessions lack. There, use REST: `gh api repos/aasish-r/jarvis/issues/<n>/comments` (read) or `gh api repos/aasish-r/jarvis/issues/<n>/comments -f body=...` (write).

## Steps

1. **Check the gate.** Read `mission.json`. If `gates.plan` is not `approved`, stop and tell the owner to approve the plan first. Do not infer approval. If the folder is missing, rebuild it from the issue and the mission page URL in the issue body.
2. **Land Wave 0** (shared contracts) on main first, yourself or via an Opus agent. Push main and gate on CI as in step 7. Mark Wave 0 tasks `done`, republish.
3. **Dispatch the wave.** Start every task of the wave at once, by its `runner`. Cloud is the default (loop.md › Runners). Never switch a `cloud` task to `local` for convenience, and dispatch a `local` task with no `local_because` as `cloud`.
   - `cloud`: a cloud session.
     - **When:** start all of the wave's cloud tasks in the owner-driven turn right after the plan is approved (or the owner says "build"). The desktop app refuses to start sessions on turns the owner didn't trigger, such as agent hand-backs and notifications.
     - **Push first:** the session clones `main` from GitHub, so everything the wave builds on (the merged earlier waves) must be on `origin/main`.
     - **How:** one one-shot routine per task through `RemoteTrigger`, with the task's model, as in [subagents.md › Starting a cloud session](../../../docs/agents/subagents.md#starting-a-cloud-session): the body shape, the ~2-minute `run_once_at`, `clear_mcp_connections: true`, and how to watch a run. Record the trigger id in the task's note (`mission.mjs task <dir> T<n> running --note "routine <id> (<model>)"`). Only when `RemoteTrigger` isn't available, use `mcp__ccd_session__start_session` in the desktop app (it can't take a model, so tell a cloud lead to use `Agent` subagents with the task's model), or else run the task `local` and tell the owner.
     - **Brief:** the repo and a self-contained brief. It opens with: "First check whether T<n> already landed (`git log origin/main`, the issue's comments). If it did, comment `T<n> done · already on main · <sha>` and stop. Otherwise comment `T<n> started` on issue #<issue>." Then the issue number, the task block verbatim, the files it owns (everything else read-only), its ACs, the commands to run, and this sentence word for word: "Push your own branch, not main, then comment on issue #<issue>: `T<n> done · branch <name> · checks: <what passed>`, or `T<n> blocked · <question>`."
     - **Watch:** expect `T<n> started` on the issue within ~5 min of `run_once_at`. Watch the comments with a `Monitor` that polls `gh api repos/aasish-r/jarvis/issues/<n>/comments?since=…` for lines starting `T<n> started|done|blocked`. If nothing comes, `RemoteTrigger` `list_runs` / `get_run_log` show why. Re-arm the routine with a new `run_once_at`, or run the task `local` and tell the owner.
   - `local`: `Agent` with `isolation: "worktree"`, `model` = the task's model, `subagent_type` = the role in `.claude/agents/`: `implementer` (sonnet code), `architect` (opus), `chores` (haiku). Same self-contained brief.
   - `lead:<name>`: an `Agent` with `subagent_type: "lead"`, or a cloud session, that runs its own worker subagents and reports ONE integrated branch.

   Set each task `running` (`mission.mjs task <dir> T<n> running`) and `mission.mjs stage <dir> build`, then republish.
4. **Track.** Cloud tasks report on the issue: `gh issue view <n> --comments`. Local agents report in their final message. Record each `done` branch: `mission.mjs task <dir> T<n> done --branch <b>`.
5. **Blocked tasks.** Answer from the brief if it already says. Otherwise `mission.mjs ask` the question, republish and ask the owner. Never guess a product answer.
6. **Merge, in dependency order**, locally into main. Local `make` checks are optional: task agents run their own, and CI is the gate (step 7).
   - Check the branch touched only the files its task `owns`. Send it back if not.
   - Check each task that changed a domain also updated that domain's `README.md`.
   - Fix semantic conflicts in an integration commit. Do not reopen the task.
7. **After the wave's last merge** run `/code-review` on the combined diff and fix the findings. Then check main is green (`gh run list --workflow CI --branch main --status completed --limit 1`; if red, fix it or tell the owner first) and push main once. Gate on CI: watch the run for your commit (`gh run watch <id> --exit-status`); a red run goes back to the task that broke it before the next wave. Each push deploys staging, and a red main blocks everyone. Never force-push main.
8. **Next wave.** Mark merged tasks `done`, republish, repeat from step 3.
9. **Hand off.** When every wave is merged, pushed and green, `mission.mjs log` the pushed commit sha and the sha before Wave 0, republish and run `/verify`.
