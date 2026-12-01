# The build loop

How a feature goes from an idea to production in this repo. Every enhancement runs through it. The skills in `.claude/skills/` (`shape`, `plan`, `build`, `verify`, `release`) carry out one stage each. This file is the contract they share: what each stage takes in, what it hands on, and where its output lives.

```
Shape ──▶ Plan ──▶ Build ──▶ Verify ──▶ Ship
     gate      gate                 gate
```

A **gate** means the owner approves before the next stage starts. Gates are never skipped and never inferred. An approval for one feature does not carry over to another.

The owner must always be able to understand the product. Each stage ends by updating the feature's mission page in plain language. When the owner says "I don't get this", treat it as a defect in the work, not in the owner.

## Where things live

| Thing | Where | Notes |
| --- | --- | --- |
| The record | One GitHub issue per feature, labelled `loop` | Brief, acceptance criteria, plan, test plan, decisions. Cloud agents read it and report on it. |
| The view | The mission page: one published Artifact per feature | Rendered from `mission.json` with `scripts/loop/render_mission.mjs`. Its URL is in the issue body. |
| Working state | `.scratch/missions/<issue>-<slug>/` | `mission.json`, the rendered `mission.html` and `evidence/` (screenshots, traces). Gitignored. The issue and the page can rebuild it. |
| Code | Task branches, then `main` | Task agents never push `main`. See [Merging](#merging). |

`scripts/loop/mission.schema.json` defines `mission.json`. Each stage fills in its own part of it, and after the first write changes it only through `node scripts/loop/mission.mjs` (usage: `scripts/loop/README.md`), which stamps the real time, validates and re-renders the page.

## Sizes

Shape sizes every feature first. Size decides how much ceremony a feature gets.

| Size | Rough shape | Market research | Plan | Test layers |
| --- | --- | --- | --- | --- |
| **S** | One screen or one behaviour, under ~5 files | none | a single task list, no waves | unit tests + 1 exploratory check |
| **M** | One domain end to end | 3 similar products | waves | unit + journey scripts + exploration |
| **L** | Several domains, or a new module | 3–5 products, deeper | waves + leads | everything, and docs pages |

A size S feature skips waves: its tasks all go in wave 1 of `mission.json`.

A bug fix is not a feature. Use `/diagnosing-bugs`, or `/production-debug` for the live instance. Those still finish with Verify.

## 1. Shape

**Goal:** turn an idea into a brief the owner agrees with. Run by the main session (Opus).

1. Read before asking. Read the touched domains' `README.md`, `GLOSSARY.md` terms, `backend/app/ai/capabilities/coverage.py` and the relevant pages. **Code wins over docs.** When they disagree, trust the code, and note the drift so Verify fixes the docs.
2. For M and L features, start a Sonnet research subagent in the background at once. It finds similar features in 3–5 real products and returns, for each, the idea, a verdict (`steal` / `avoid` / `note`) and a URL. It looks for patterns to borrow, not for feature parity.
3. Interview the owner. **Ask one question per message, and always give your recommended answer**, so the owner can push back on something concrete. Walk the decision tree in dependency order. Prefer multiple-choice questions.
4. Challenge the idea, don't just transcribe it. Hold every idea against the **Powerful but simple** rule in `AGENTS.md`: can an existing primitive do this? Does it add a mode, a screen, a noun or a confirmation? When the owner is vague, say what you think they mean and ask whether that's right. When an idea is weak, say so and say why.
5. Offer 2–3 approaches with trade-offs, cite the research findings, and recommend one. For a UI change, the owner sees them first as side-by-side mock-ups (`brief.mockups`).
6. Write the brief:
   - the problem in one paragraph;
   - the chosen approach;
   - **acceptance criteria** as `AC1: When <situation>, Jarvis <observable behaviour>`. Each one must be checkable from the outside. "Fast" and "intuitive" are not criteria;
   - what's out of scope;
   - the size.
7. Create the issue (`gh issue create --label loop`), fill `mission.json` (`stage: "shape"`, `brief`), render and publish the mission page, and put its URL in the issue.

**Gate:** the owner approves the brief.

## 2. Plan

**Goal:** a plan that smaller models can run in parallel without stepping on each other. Run by the main session (Opus).

### Tasks

Each task in the issue uses this format, and the same fields go into `mission.json`:

```markdown
### T3 · Trend endpoint for recurring spend
- wave: 1
- model: sonnet
- runner: cloud
- depends: T1
- owns: backend/app/domains/finance/trends.py, backend/tests/domains/test_finance_trends.py
- done when: AC2, AC3 hold; `make test-backend` passes
```

A `local` task adds one line, `- local because: <what it needs that a cloud session lacks>` (see [Runners](#runners)).

- **owns** lists every file the task may create or change. Two tasks in the same wave never own the same file. A file a task needs but doesn't own is read-only for it.
- **done when** names the acceptance criteria the task proves and the command that proves it.

### Waves

- **Wave 0 is the shared contracts**: types, API request and response shapes, DB migrations, new capability signatures. It is small and lands on `main` before anything else starts.
- Each later wave holds tasks that depend only on earlier waves. **Keep a wave to about 4 parallel tasks.** Review and integration are the real limit, and so is the owner's ability to follow along.
- **Hot files** are touched by almost every feature: `frontend/src/App.tsx`, `frontend/src/viewComponents/registry.ts`, `backend/app/ai/capabilities/coverage.py`, `backend/app/domains/README.md`, `GLOSSARY.md`, `Makefile` and `AGENTS.md`. Assign each one to Wave 0 or to one integration task. Never let two tasks share one.

### Model routing

Pick the cheapest model that will get it right:

| Model | Give it a task when |
| --- | --- |
| `opus` | It needs judgment: shared contracts, migrations, auth or security, cross-domain logic, concurrency, or a requirement still ambiguous after Shape. Also integration and anything that has already failed once with Sonnet. |
| `sonnet` | The default. A well-specified change within one domain or one screen, with tests. Leading a workstream. Writing journey scripts and docs pages. |
| `haiku` | No design decisions: mechanical edits from an exact spec, renames, running lint and tests, filing issues, exploratory browser testing from a written scenario, docs drift checks. |

### Runners

**Cloud is the default.** The owner wants as much of the loop as possible to run on cloud agents, not on their machine. The same default covers delegated work outside the loop; see [subagents.md › Runners](subagents.md#runners). Every task is `cloud` unless it needs something only this machine has. A `local` task says what that is in its task block (`- local because: …`) and in `mission.json` (`local_because`), and `check_plan.mjs` fails a `local` task that has no reason. "It's small", "it's faster to merge" and "I want to watch it" are not reasons.

| Runner | Use when | How it reports |
| --- | --- | --- |
| `cloud` | **Default.** Any task whose brief stands on its own and that ends in a branch. | Comments on the issue: `T3 done · branch <name> · <test command> passed`, or `T3 blocked · <question>`. Cloud sessions can't message the orchestrator, so the issue is the channel. |
| `local` | Only when the task needs local-only access: staging SSH, the Android SDK, the owner's browser or credentials, or live back-and-forth with the owner. It runs as a subagent in its own worktree. | Its final report. |
| `lead:<name>` | A workstream of 3+ related tasks in one area. The lead is a Sonnet (or Opus) agent, local subagent or cloud session, that runs its own workers. Subagents can nest 3 levels deep. It integrates the workstream and reports **one** branch. | Same as its runner. |

Every brief stands on its own: the issue number, the task block, the files it owns, the acceptance criteria, the commands to run and how to report. A cloud agent never sees this conversation.

Write the **test plan** here as well, not after building. Turn each acceptance criterion into one or more scenarios (`S1 → AC1`), each tagged with the layer that checks it (see [Verify](#4-verify)).

Fill `mission.json` (`stage: "plan"`, `plan`, `tests.scenarios` all `pending`), republish, and update the issue.

**Gate:** the owner approves the plan.

## 3. Build

**Goal:** working code on `main` that matches the plan. Run by the orchestrator, the main session.

1. Land Wave 0 first, done by the orchestrator or an Opus task.
2. Dispatch each wave's tasks as the plan says, all at once. Mark each one `running` on the mission page.
3. Task agents write **behaviour tests at their module's boundary**: what the module promises, not its private helpers. Unit tests are how agents check their own work in seconds, and they cover the edge cases a browser never reaches. Each task must leave `make test-backend` / `make test-frontend` green.
4. A task that changes a domain's behaviour updates that domain's `README.md` in the same branch.
5. When a task reports `done`, merge it (see below). When it reports `blocked`, answer it from the brief, or take the question to the owner. Never guess an answer to a product question.
6. Republish the mission page as tasks change state.

### Merging

- Merge branches **in dependency order**. Local `make` checks are optional: each task agent runs its own, and CI is the gate.
- A cleanly merged branch can still break behaviour (a semantic conflict). Fix it in an integration commit rather than reopening the task.
- After the last merge, run `/code-review` over the combined diff and fix what it finds.
- Push `main` once per wave and gate on CI: watch the run for your commit, and send a red run back to the task that broke it before the next wave starts. Each push deploys staging, and a red `main` blocks every other session.
- Before pushing, check the last finished CI run on main: `gh run list --workflow CI --branch main --status completed --limit 1`. Other sessions push too, and a newer push cancels the older run, so a break can surface on your commit. If main is already red, fix it or tell the owner before you push on top of it.

## 4. Verify

**Goal:** proof that the feature works on staging, which the owner can check in five minutes. Run by the orchestrator, with Haiku testers.

### Prerequisites

Journey scripts and testers sign in as the staging test account (`E2E_EMAIL` / `E2E_PASSWORD`). The **owner** creates it, once, with `node scripts/e2e/new-staging-account.mjs`: it refuses anything but staging, generates the password, writes the gitignored `frontend/e2e/.env.e2e.local` and sets the repository secrets without printing them. Agents never mint credentials. When the account is missing or its login fails, stop and ask the owner to run the script.

### Layers

Wait for the `Deploy Staging` workflow to go green for the commit (`gh run watch`), and check that it really deployed the feature: its *Deploy on VM* step ran for a sha that contains it, and `/api/health` on staging reports that sha. A green run can skip the VM. Then run the layers:

| Layer | What | Who | Runs |
| --- | --- | --- | --- |
| Unit | Logic and edge cases | already green from Build | every push, in CI |
| Journey scripts | Committed Playwright specs under `frontend/e2e/`, one per user journey, run headless against staging with the test account | Sonnet writes them, CI runs them | every staging deploy |
| Exploration | A Haiku agent per scenario group (about 4 at once), each driving **its own headless browser**, never a shared one, from the written scenarios. It tries the edges of the feature and saves screenshots to `evidence/`. | Haiku | new or changed features only |

- Exploration agents report each scenario as `pass` / `fail` / `skip`, with evidence and notes. A `fail` comes with steps to reproduce.
- When an explored scenario passes and covers a journey worth keeping, a Sonnet task turns it into a committed journey script. Exploration finds problems. Scripts stop them coming back.
- **Docs:** a Haiku pass compares the changed modules against their pages on the docs site (`docs-site/`), scoped to the plan's `owns` so other sessions' changes don't show up (`make docs-drift SINCE=<sha> MISSION=<dir>`). A Sonnet task updates the pages. Code wins: the docs follow the code, never the other way round.
- Failures go back to Build as new tasks. Repeat until every scenario passes or the owner accepts a known gap.

Fill `tests` and `docs` in `mission.json`, set `stage: "verify"` and republish. Every acceptance criterion now shows the scenarios that prove it and their screenshots.

**Gate:** the owner reads the test report on the mission page and says ship.

## 5. Ship

Run through `/release`, which only the owner can invoke (`disable-model-invocation`), and only after the owner explicitly says ship for this feature.

1. Tag the next patch version after the latest `v*` tag (`git tag --sort=-creatordate | head -1`), and push the tag, prefixing each command with `LOOP_SHIP_APPROVED=1` (the guard hook in `scripts/hooks/` blocks `v*` tags without it). The `Deploy Production` workflow promotes the image staging built.
2. Watch the workflow, then check `https://jarvis-assist.help/api/health`.
3. Close the issue with a link to the mission page. Set `stage: "shipped"` and republish.

Never create a `v*` tag unasked, not even to "test the pipeline".

## Keeping the tests lean

The owner reads acceptance criteria, not tests. Tests are for the agents, so they have to earn their keep. About once a month, or after a large feature, a Haiku task runs a **test audit**. It lists tests that duplicate each other, only pin private internals, or have been skipped for a long time. Each one gets a one-line reason. The owner approves the list, and only then are the tests deleted. A test that guards an edge case found in production is never pruned.

## Status words

Tasks and scenarios use only these: `pending`, `running`, `blocked`, `done` (tasks) / `pass` (scenarios), `fail`, `skip`.
