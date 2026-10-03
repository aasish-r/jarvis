# Phase 2: MVP — Smallest Jarvis You'd Use Nightly

## Goal
Set goals, write journal entries, AI extracts structured data, see progress and weekly summaries.

## Components
| Component | Description | Status |
|-----------|-------------|--------|
| Goals | CRUD goals with name, target, category, deadline | `done` |
| Journal | Evening entry with autosave, date strip for history, read-only past entries | `done` |
| AI Extraction | Triage + extract journal → suggestions (act-then-confirm via bell dropdown) | `done` |
| Progress Dashboard | Consistency streak, per-domain body, goal momentum (widget-powered) | `done` |
| Weekly Summary | AI-generated narrative with patterns, wins, reflection prompts | `done` |

### Additional components built (not in original plan)
| Component | Description | Status |
|-----------|-------------|--------|
| Suggestions system | List, count, dismiss, bulk confirm, inline edit with LLM re-parse | `done` |
| Suggestion materializers | Approve → insert into domain tables (fitness, nutrition, sleep, etc.) | `done` |
| Goal Progress | Model, extraction, narration tending, weekly summary integration | `done` |
| User settings | Push level, widget order, rail state — persisted per user | `done` |
| Today narration | LLM-generated greeting + tending goals for dashboard | `done` |
| Companion rail widgets | 10 widgets (streak, momentum, open goals, etc.) + edit mode | `done` |
| Bell dropdown | Suggestion cards with inline edit, approve/dismiss | `done` |
| Design system | Custom warm palette, Fraunces + Inter fonts, Tailwind v4 tokens | `done` |
| Mobile responsive | Hamburger nav, stacked rail, responsive layout | `done` |
| Keyboard accessibility | Focus trapping, Enter/Escape, arrow key reorder | `done` |
| Structured logging | Request ID middleware, per-layer logging (AI, core, domains, widgets) | `done` |
| Journal date strip | Date navigation strip with read-only past entry viewing | `done` |
| Audit logging | All LLM calls logged to ai_audit_logs | `done` |

## Deviations from Original Plan
- **No Shadcn/ui** — built a custom design system with warm palette instead
- **Suggestion system** was not originally planned as a separate component — emerged from the act-then-confirm pattern needing a proper workflow (bell dropdown, inline edit, bulk actions)
- **10 companion rail widgets** were added to make the dashboard richer — not originally scoped
- **Goal Progress** became its own model + extraction pipeline — originally goals were static CRUD only
- **Structured logging** was added for observability — not in Phase 2 plan
- **Journal date strip** was designed and built as a Phase 2 addition (conversational search deferred to Phase 4)

## Open Questions
- All resolved during implementation
