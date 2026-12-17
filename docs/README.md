# Docs

Entry point for "where is the doc for X". Trust the sources below as canonical. When code and docs disagree, the code wins.

| Source | Purpose |
| --- | --- |
| `docs/vision/README.md` | What Jarvis is for: the product goal and a two-minute explainer video. |
| `docs/vision/plan.md` | The plan from today to the goal, with the proof of concept marked. |
| `docs/agents/loop.md` | The build loop every feature follows: Shape → Plan → Build → Verify → Ship. |
| `docs/agents/` | Agent conventions: `loop.md`, `cloud-sessions.md`, `issue-tracker.md`, `triage-labels.md`, `domain.md`, `subagents.md`. |
| `GLOSSARY.md` | Domain vocabulary — the ubiquitous language used across code and docs. |
| `docs/architecture.md` | How the system is put together: backend, frontend, Assistant, data. |
| `docs/adr/` | Durable architecture decisions, one numbered ADR per decision. |
| `docs/design-system.md` | Design-system reference; the live source is `frontend/src/ui/README.md` (tokens in `frontend/src/index.css`). |
| `backend/app/domains/<domain>/README.md` | Living behavior record for each backend domain, indexed by `backend/app/domains/README.md`. |
| `docs-site/` | Public product docs served at docs.jarvis-assist.help (in progress). When code and docs disagree, the code wins. |

Also live (not archived): `docs/runbook/deployment.md` and `docs/structured-logging.md`.

Feature briefs and plans live on GitHub issues labelled `loop`, not in repo docs. The old product plans, specs, research, mockups, wayfinder maps and project docs (`PROJECT.md`, `BACKLOG.md`) are archived under `docs/archive/product/`.

## Archive

Everything under `docs/archive/` is historical: dated files, phase plans (`phase*.md`, `phase<N>-*.md`), and `*-COMPLETE` files must not be treated as current guidance.
