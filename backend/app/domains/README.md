# Backend domains

Ownership index for `backend/app/domains/`. Each live domain directory owns one
slice of behavior; its own `README.md` is the living record of what it does.
Find the owning domain here before dispatching a change — logic often lives in a
sibling domain's service (for example, goal evidence reads live in
`progress/service.py`, not `goals/`). See
[`docs/agents/domain.md`](../../../docs/agents/domain.md) for the convention.

| Domain | Responsibility |
| --- | --- |
| [assistant_actions](./assistant_actions/README.md) | Persisted record of what the Assistant did: staged destructive Capabilities (`PendingAction`) and reversible writes with undo recipes (`AssistantAction`). |
| [audit](./audit/README.md) | Per-user `ai_audit_logs` trail: one row per AI/assistant call with input summary, output, model, and user decision. |
| [comments](./comments/README.md) | Per-task comments and their image attachments, including the direct-to-GCS signed-URL upload flow. |
| [coaching](./coaching/README.md) | Coach foundations: the deterministic `Signal` framework and one-per-turn selection (#173), the day loop with reasons on the item (#182/ADR-0035), check-backs on overdue tasks (#183), and the daily digest whose rows are also the journal page's Journal prompts (source coach or journal, ADR-0059). No separate commitment object: a promise is an ordinary task. |
| [conversation](./conversation/README.md) | The Conversation: the persistent thread of user and assistant turns, plus Capability execution, confirmation, approval, and undo. |
| [daily_reflections](./daily_reflections/README.md) | The once-a-day AI reflection: a short narrative and one reflection question per local calendar date. |
| [events](./events/README.md) | Generic, user-recorded dated `GenericEvent`s with a free-form JSON payload. |
| [finance](./finance/README.md) | The owner's money ledger: bank, credit-card and loan accounts, Heads, the Expense primitive (total paid + My share), One-off flags, Bills, one itemised Available read over a payday window, finance-owned planned/actual task costs, and the unlock resolver that opens locked card, loan and CAS statements from private facts (asking in the bell for what is missing). |
| [fitness](./fitness/README.md) | Workout/activity logging, body-weight tracking, calorie and MET estimation, and the fitness dashboard, charts, and milestones. |
| [foods](./foods/README.md) | The food catalogue, meal ingredients, and per-user unit conversions used to resolve and price meals. |
| [gcal](./gcal/README.md) | Google Calendar integration: OAuth connection lifecycle, calendar selection, and read-through event fetches that feed the day plan. |
| [goals](./goals/README.md) | The user's goals (optionally nested) and the progress notes recorded against them. |
| [guidelines](./guidelines/README.md) | The user's standing guidelines: short text rules (optionally "hard") with a day-of-week mask that shape planning and advice. |
| [health](./health/README.md) | The user's health record: issues and dated occurrences, visit briefs, shared-profile access, issue merges, and cycle context. |
| [health_connect](./health_connect/README.md) | Ingestion boundary for Android Health Connect: paired-device pushes of periods, workouts, daily activity, and additive sleep evidence. |
| [journal](./journal/README.md) | The daily journal entry, the Assistant's silent read of its new lines in a hidden per-day thread (ADR-0059), and the Journal margin's notes (done or needs your OK) anchored to the lines that caused them. Journal prompts are `coaching` digest rows. |
| [learnings](./learnings/README.md) | A user's distilled lessons and the dated evidence that they were followed, drifted from, or noticed. |
| [limitations](./limitations/README.md) | Distinct user intents the Assistant could not fulfil, auto-merged by similarity and counted as demand. |
| [memory](./memory/README.md) | The "what Jarvis knows" record: durable facts in the user's words with provenance and an optional weekly recurrence, recalled across conversations, edited/forgotten through Capabilities, and reviewed in Settings; also holds the encrypted private facts (name, date of birth, PAN, card last fours) that statement passwords are derived from. |
| [mental](./mental/README.md) | Mental-fitness logs and the focus system: habits, focus dashboard/overview, the rule-based coach, and the plan-vs-reality overlay. |
| [monthly_reflections](./monthly_reflections/README.md) | The month-scoped AI reflection: a narrative and one reflection question per calendar month. |
| [notes](./notes/README.md) | The user's note lists: named collections of notes (body, URL, favourite, tags) that can be linked to tasks. |
| [notifications](./notifications/README.md) | Scheduled notifications, their delivery channels (Web Push, FCM), and the in-app bell inbox. |
| [nutrition](./nutrition/README.md) | Meal logs and their ingredients: what was eaten, macros, portions, cheat flags, and explicit skips. |
| [planner](./planner/README.md) | The day plan: scheduled slots, recurring slot series, focus sessions, and session feedback. |
| [profiles](./profiles/README.md) | The user's body/profile facts (sex at birth, birth year, height, primary goal, weekly cheat limits) used to compute fitness targets. |
| [progress](./progress/README.md) | Read-only aggregation for the Progress page's Transformation Calendar, cross-reading other domains and writing nothing. |
| [settings](./settings/README.md) | Per-user preferences: push level, coach consent, enabled Widgets, and planner setup. |
| [sleep](./sleep/README.md) | Sleep: manual logs (bed/wake times, quality, naps) plus device sleep evidence and the server-side sleep/wake inference the coach reads. |
| [suggestions](./suggestions/README.md) | The review queue ("bell") for AI-extracted items, auto-materialized when confident or held `pending` for the user. |
| [tasks](./tasks/README.md) | The user's tasks: lifecycle, deferral, ordering, reminders, and the per-task transition log. |
| [timetable](./timetable/README.md) | The declared weekly timetable: recurring routine windows, the inference-seeded first draft, free-block arithmetic, and the declared-vs-inferred sleep gap signal. |
| [weekly_summaries](./weekly_summaries/README.md) | The week-scoped AI summary: narrative, patterns, wins, promises, and one reflection question. |
| [wellbeing](./wellbeing/README.md) | Digital-attention telemetry from the Chrome extension and Android app: device pairing, event ingest, rollups, and the read-side summary. |
