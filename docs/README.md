# Docs

Entry point for "where is the doc for X". Trust the sources below as canonical.

| Source | Purpose |
| --- | --- |
| `GLOSSARY.md` | Domain vocabulary — the ubiquitous language used across code and docs. |
| `docs/architecture.md` | How the system is put together: backend, frontend, Assistant, data. |
| `docs/adr/` | Durable architecture decisions, one numbered ADR per decision. |
| `docs/design-system.md` | Design-system reference; the live source is `frontend/src/ui/README.md` (tokens in `frontend/src/index.css`). |
| `backend/app/domains/<domain>/README.md` | Living behavior record for each backend domain, indexed by `backend/app/domains/README.md`. |
| `docs/agents/` | Agent conventions: `issue-tracker.md`, `triage-labels.md`, `domain.md`. |
| `docs/product/project/` | Active product/project docs: `PROJECT.md`, `BACKLOG.md`. |

Also live (not archived): `docs/runbook/deployment.md` and `docs/structured-logging.md`.

`docs/product/` now contains only `project/`; the older product plans, specs, research, mockups, and wayfinder maps were archived under `docs/archive/product/`.

## Archive

Everything under `docs/archive/` is historical: dated files, phase plans (`phase*.md`, `phase<N>-*.md`), and `*-COMPLETE` files must not be treated as current guidance.
