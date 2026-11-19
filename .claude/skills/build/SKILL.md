---
name: build
description: Use when the owner approves a plan or asks to build a `loop` issue. Dispatches the plan's tasks in waves, merges their branches into main and hands off to /verify. Refuses unless the plan gate is approved.
---

# Build

Stage 3 of the loop. Shared rules (merging, status words, runners, where things live): [docs/agents/loop.md](../../../docs/agents/loop.md). You are the orchestrator. Do the steps below.

Mission folder: `.scratch/missions/<issue>-<slug>/`. "Republish" always means: `node scripts/loop/render_mission.mjs <dir>`, then the Artifact tool on `<dir>/mission.html` with the SAME file path every time. No Artifact tool: give the owner the absolute path of `mission.html`.

`gh issue ...` needs GraphQL, which cloud sessions lack. There, use REST: `gh api repos/aasish-r/jarvis/issues/<n>/comments` (read) or `gh api repos/aasish-r/jarvis/issues/<n>/comments -f body=...` (write).

## Steps

1. **Check the gate.** Read `mission.json`. If `gates.plan` is not `approved`, stop and tell the owner to approve the plan first. Do not infer approval. If the folder is missing, rebuild it from the issue and the mission page URL in the issue body.
2. **Land Wave 0** (shared contracts) on main first, yourself or via an Opus agent. Run `make test-backend test-frontend lint typecheck`. Push main. Mark Wave 0 tasks `done`, republish.
3. **Dispatch the wave.** Start every task of the wave at once, by its `runner`. Cloud is the default (loop.md › Runners). Never switch a `cloud` task to `local` for convenience, and dispatch a `local` task with no `local_because` as `cloud`.
   - `cloud`: start a cloud session. In the Claude desktop app use `mcp__ccd_session__start_session` with `target: "cloud"`, `context: "fresh"` and `initiation: "user_asked"`. The app may ask the owner to click to start it, so tell them. Elsewhere use the remote-session tool your harness has, or `claude --cloud "<brief>"` from Bash after pushing. Cloud sessions start from main and can't take a `model`, so tell a cloud lead to do its work through `Agent` subagents with the task's model. Pass the repo and a self-contained brief: issue number, the task block verbatim, the files it owns (everything else read-only), its ACs, the commands to run, and this sentence word for word: "Push your own branch, not main, then comment on issue #<n>: `T<n> done · branch <name> · checks: <what passed>`, or `T<n> blocked · <question>`." If no such tool exists, run the task as `local` instead and tell the owner you did.
   - `local`: `Agent` with `isolation: "worktree"`, `model` = the task's model, `subagent_type` = the role in `.claude/agents/`: `implementer` (sonnet code), `architect` (opus), `chores` (haiku). Same self-contained brief.
   - `lead:<name>`: an `Agent` with `subagent_type: "lead"`, or a cloud session, that runs its own worker subagents and reports ONE integrated branch.

   Set each task `running` in `mission.json`, `stage: "build"`, then republish.
4. **Track.** Cloud tasks report on the issue: `gh issue view <n> --comments`. Local agents report in their final message. Record each `done` branch in `mission.json`.
5. **Blocked tasks.** Answer from the brief if it already says. Otherwise put the question in `needs_owner`, republish and ask the owner. Never guess a product answer.
6. **Merge, in dependency order**, locally into main. After EACH merge run `make test-backend test-frontend lint typecheck`.
   - Check the branch touched only the files its task `owns`. Send it back if not.
   - Check each task that changed a domain also updated that domain's `README.md`.
   - Fix semantic conflicts in an integration commit. Do not reopen the task.
7. **After the wave's last merge** run `/code-review` on the combined diff and fix the findings. Then check main is green (`gh run list --workflow CI --branch main --status completed --limit 1`; if red, fix it or tell the owner first) and push main once. Each push deploys staging, and a red main blocks everyone. Never force-push main.
8. **Next wave.** Mark merged tasks `done`, republish, repeat from step 3.
9. **Hand off.** When every wave is merged and pushed, record the pushed commit sha and the sha before Wave 0 in the `log`, set `stage: "build"`, republish and run `/verify`.
