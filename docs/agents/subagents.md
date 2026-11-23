# Subagents

How the build loop (`docs/agents/loop.md`) hands work to other agents in Claude Code.

## Models

Use the aliases `opus`, `sonnet` and `haiku`. They always point at the current model of each tier, so nothing here goes stale when a new model ships. Don't write dated model ids in skills, agent files or briefs.

A subagent's model is chosen in this order:

1. the `model` passed to the `Agent` call;
2. the `model` in the role's frontmatter (`.claude/agents/<role>.md`);
3. otherwise it inherits the session's model.

Routing, in short: `opus` for judgment (contracts, migrations, auth, cross-domain, integration, or a task Sonnet already failed), `sonnet` by default (a well-specified change in one domain, leading a workstream, journey scripts, docs pages), and `haiku` for no-decision work (mechanical edits from an exact spec, lint and test runs, exploratory testing from written scenarios, drift checks). The full table is in [loop.md › Model routing](loop.md#model-routing). Pick the cheapest model that will get it right.

## Roles

`.claude/agents/` defines one role per kind of work. Pass it as `subagent_type`:

| Role | Model | Use for |
| --- | --- | --- |
| `implementer` | sonnet | A planned task: owns only its listed files, writes behaviour tests at the module boundary, updates the domain README. |
| `architect` | opus | Contracts, migrations, auth, cross-domain and hard tasks. |
| `lead` | sonnet | A workstream of 3+ related tasks: runs its own workers and integrates one branch. |
| `chores` | haiku | Exact-spec mechanical work. Makes no design decisions. |
| `tester` | haiku | Runs written scenarios against staging in its own headless browser and reports `pass` / `fail` / `skip` with evidence. Never edits app code. |

## Runners

**Cloud is the default for all delegated work, not only loop tasks.** Bug fixes, audit fixes, chores and one-off changes run in the cloud too. The owner wants this work off their machine. Run work locally only when it needs something only this machine has: staging SSH, the Android SDK, the owner's browser or credentials, or live back-and-forth with the owner. "It's small", "it's outside the loop", "it's faster to merge" and "I want to watch it" are not reasons.

A loop task's `runner` (see [loop.md › Runners](loop.md#runners)) decides how it starts:

- `cloud` (the default): a separate cloud session with a self-contained brief. It pushes its own branch and comments on the issue, because it can't message the orchestrator. The orchestrator pushes `main` first (the session clones `main` from GitHub) and starts the whole wave as one-shot routines in the owner's turn right after plan approval ([Starting a cloud session](#starting-a-cloud-session)). The brief opens with an "already landed?" check and a `T<n> started` comment; see the `build` skill, step 3.
- `local`: an `Agent` call with `isolation: "worktree"`, the task's model and its role. It reports in its final message. Only for tasks that need local-only access, with the reason recorded as `local_because`.
- `lead:<name>`: a `lead` agent, local or cloud, that dispatches its own workers.

Work outside the loop (a bug fix, an audit item, a chore) also goes to a **cloud session**, started the same way as a loop task (see [Starting a cloud session](#starting-a-cloud-session)), in a turn the owner started. It starts from `main` on GitHub, so push first if `main` is ahead. Give it a branch name to push to. A cloud session doesn't report back to the orchestrator, so the brief also says where to report: a comment on the related issue if there is one, or the pushed branch alone. The orchestrator then fetches the branch, reviews it and merges it. Don't use `Agent` with `isolation: "remote"` for this: where it isn't enabled it quietly runs the agent in a local worktree instead (seen 2026-11-20). Use `isolation: "worktree"` only under the local-only exception above, and say why in the dispatch.

## Starting a cloud session

Start every cloud session, loop task or not, as a **one-shot routine** through the `RemoteTrigger` tool (load it with `ToolSearch select:RemoteTrigger`). It works from any harness, including a CLI or background session, and it takes a model per session. First proven on #543 Wave 0 (2026-11-23): two routines fired, commented on the issue and pushed their branches.

1. **Push first.** The session clones `main` from GitHub. Anything it needs must be on `origin/main`.
2. **Get the time:** `date -u +%Y-%m-%dT%H:%M:%SZ`. Set `run_once_at` about 2 minutes later. It must be in the future. Don't also call `run`: the task may start twice.
3. **Create** with `{action: "create", body}`, one routine per task:

   ```json
   {
     "name": "#<issue> T<n> (Wave <w>)",
     "run_once_at": "<UTC, ~2 min ahead>",
     "enabled": true,
     "clear_mcp_connections": true,
     "job_config": {"ccr": {
       "environment_id": "env_01G42YJJEpKRWN3PyyL9Tnwz",
       "session_context": {
         "model": "claude-opus-5-5 | claude-sonnet-5-5 | claude-haiku-5-5",
         "sources": [{"git_repository": {"url": "https://github.com/aasish-r/jarvis"}}],
         "allowed_tools": ["Bash", "Read", "Write", "Edit", "Glob", "Grep"]
       },
       "events": [{"data": {
         "uuid": "<fresh lowercase v4 uuid>", "session_id": "", "type": "user",
         "parent_tool_use_id": null,
         "message": {"role": "user", "content": "<the self-contained brief>"}
       }}]
     }}
   }
   ```

   - **The brief lives on the issue, the prompt points at it.** Post the brief as an issue comment (`gh api repos/aasish-r/jarvis/issues/<n>/comments -F body=@<brief.md> --jq .id`), then make the routine's `content` a short pointer: "You are task T<n> of issue #<issue> … Your complete, self-contained brief is the issue comment with id <id>. Fetch it with `gh api repos/aasish-r/jarvis/issues/comments/<id> --jq .body`, read it in full and follow it exactly." This keeps the create call small and leaves the brief on the issue beside the task's status comments. Proven on #543 Wave 1 (2026-11-23). A brief carries no secrets, so it can go on the issue.
   - **Model:** the task's tier, as the current full id (the aliases `opus`/`sonnet`/`haiku` are for `Agent` calls only). A cloud lead can be started on its own model and still use `Agent` subagents for its workers.
   - **`clear_mcp_connections: true`:** without it the server attaches the owner's connectors, which a task doesn't need.
   - **The environment id** is the account's default cloud environment. If creation fails on it, look it up again (the `schedule` skill lists environments).
4. **Watch:** the issue comments (`T<n> started` within ~5 min, then `done` or `blocked`), or `RemoteTrigger` `list_runs` with the trigger id, which gives the session URL. `get_run_log` shows what a run did when it goes quiet.
5. **Clean-up:** a one-shot disables itself after it fires. The API can't delete routines, so spent ones stay in the list at https://claude.ai/code/routines for the owner to clear.

Fall back to `mcp__ccd_session__start_session` (`target: "cloud"`, `context: "fresh"`, `initiation: "user_asked"`) only in the desktop app when `RemoteTrigger` isn't available. `claude --cloud "<brief>"` doesn't work from an agent's Bash: it refuses a non-interactive terminal.

## Nesting

Subagents can nest up to 3 levels: orchestrator → lead → worker. A worker does the work itself and doesn't spawn more agents. Keep briefs self-contained at every level: a subagent sees only its prompt, never the conversation that produced it.

## Not used yet

Claude Code agent teams are still experimental and are out of scope. Parallel work goes through subagents and cloud sessions, with the issue as the shared channel.
