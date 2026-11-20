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

- `cloud` (the default): a separate cloud session with a self-contained brief. It pushes its own branch and comments on the issue, because it can't message the orchestrator. The orchestrator pushes its own branch first (a session started from a worktree starts from it) and starts the whole wave in the owner's turn right after plan approval. The brief opens with an "already landed?" check and a `T<n> started` comment; see the `build` skill, step 3.
- `local`: an `Agent` call with `isolation: "worktree"`, the task's model and its role. It reports in its final message. Only for tasks that need local-only access, with the reason recorded as `local_because`.
- `lead:<name>`: a `lead` agent, local or cloud, that dispatches its own workers.

Work outside the loop (a bug fix, an audit item, a chore) also goes to a **cloud session**, started the same way as a loop task (the `build` skill, step 3: `mcp__ccd_session__start_session` with `target: "cloud"` in the desktop app, or `claude --cloud "<brief>"` elsewhere), in a turn the owner started. It starts from `main` on GitHub, so push first if `main` is ahead. Give it a branch name to push to. A cloud session doesn't report back to the orchestrator, so the brief also says where to report: a comment on the related issue if there is one, or the pushed branch alone. The orchestrator then fetches the branch, reviews it and merges it. Don't use `Agent` with `isolation: "remote"` for this: where it isn't enabled it quietly runs the agent in a local worktree instead (seen 2026-11-20). Use `isolation: "worktree"` only under the local-only exception above, and say why in the dispatch.

## Nesting

Subagents can nest up to 3 levels: orchestrator → lead → worker. A worker does the work itself and doesn't spawn more agents. Keep briefs self-contained at every level: a subagent sees only its prompt, never the conversation that produced it.

## Not used yet

Claude Code agent teams are still experimental and are out of scope. Parallel work goes through subagents and cloud sessions, with the issue as the shared channel.
