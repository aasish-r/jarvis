# Reflect Learnings

**Date:** 2026-07-01
**Status:** Draft for review

## Goal

Add a `Reflect -> Learnings` page that turns repeated journal observations into durable self-knowledge Jarvis can use later.

The page should answer:

- What have I learned about how I actually work?
- When did I follow that learning?
- When did I drift from it?
- What journal evidence made this learning stronger or weaker?
- How should Jarvis use this when planning or course-correcting my day?

The core example:

> If I wait for a perfect 1 hour session, I often do nothing. A 30 minute start is still momentum.

This becomes a learning Jarvis can reinforce when a future day slips.

## Scope

V1 includes:

- New `Reflect -> Learnings` nav item.
- Learning list with counts for `followed`, `drifted`, and `noticed` evidence.
- Learning detail panel with the lesson, trigger pattern, reframe, Jarvis reminder, and journal evidence.
- Manual create/edit/archive for learnings.
- Journal extraction can suggest a new learning or attach a journal moment to an existing learning.
- Planner and coaching prompts can read active learnings as context.

Out of scope for V1:

- Separate limiting-belief table.
- Belief-strength scoring.
- Therapy-style exercises or worksheets.
- Automated planner enforcement.
- Complex taxonomy beyond a few optional tags.
- New charting library.

## Product Model

A learning is the useful response Jarvis should remember, not just the fear or mistake.

Good learning:

```text
Title: Trust yourself at the start
Trigger pattern: I feel like I can't do it when I start something new.
Reframe: This feeling has appeared before and was not reliable evidence.
Jarvis reminder: Remind me of prior starts where I figured it out.
```

Limiting beliefs should live inside this model as `trigger_pattern`, not as a separate `kind` in V1.

Reason:

- The belief is usually the source pattern.
- The learning is the action/reframe Jarvis should use.
- Keeping them together avoids a second page and avoids asking Jarvis to join two records later.

Example:

```text
Journal: I always feel I can't do it when I start something new.
Learning: Trust yourself at the start.
Trigger pattern: I feel I can't do it.
Reframe: You have felt this before and still figured it out.
Evidence followed: Started the Android app anyway and made progress.
Evidence drifted: Avoided the first draft because it felt too big.
```

A separate `limiting_belief` kind becomes useful later only if the product adds a different workflow for beliefs: evidence exercises, strength over time, or explicit belief rewriting. V1 does not need that.

## UI

Add `Learnings` under the existing `Reflect` dropdown:

```text
Reflect
- Journal
- Learnings
- Weekly summary
```

The page uses the same warm, quiet single-column Jarvis styling as Journal and Guidelines.

### Page Layout

Use a two-region layout on desktop, collapsing to one column on mobile:

- Left: active learning list and journal-derived suggestions.
- Right: selected learning detail.

Each learning card shows:

- title
- short lesson/reframe
- total evidence count
- three compact chips: `Followed N`, `Drifted N`, `Noticed N`

The selected detail panel shows:

- title
- lesson
- trigger pattern
- reframe
- Jarvis reminder
- evidence split into `Followed`, `Drifted`, and `Noticed`
- "Where this can help next" notes for planner/journal/coaching use

### Evidence Polarity

Evidence is not just failure tracking.

Use three polarities:

- `followed`: the user acted according to the learning.
- `drifted`: the user forgot or acted against the learning.
- `noticed`: neutral mention that reinforces, clarifies, or repeats the pattern.

Example:

```text
Learning: Don't put a high bar to start

Followed:
- Did 30 minutes even though I wanted 1 hour. Got the draft moving.

Drifted:
- Skipped because I couldn't do a full session.

Noticed:
- I keep treating short work as useless.
```

## Data Model

Add two tables.

### `learnings`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid/string PK | |
| user_id | FK users | |
| title | text | short card title |
| lesson | text | main remembered lesson |
| trigger_pattern | text nullable | fear, belief, context, or repeated setup |
| reframe | text nullable | healthier interpretation or response |
| jarvis_reminder | text nullable | how Jarvis should phrase/use it |
| tags | JSON/text | optional simple strings like `focus`, `self-trust`, `planning` |
| status | string | `active` or `archived` |
| created_at | datetime | |
| updated_at | datetime | |

No `kind` column in V1. Tags are enough.

### `learning_evidence`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid/string PK | |
| learning_id | FK learnings | |
| user_id | FK users | duplicate for scoped queries |
| input_source_id | FK input_sources nullable | journal entry source |
| occurred_on | date | user's local journal date |
| polarity | string | `followed`, `drifted`, `noticed` |
| summary | text | short user-visible evidence |
| quote | text nullable | short source phrase, if useful |
| created_at | datetime | |

Index:

- `(user_id, status)` on `learnings`
- `(user_id, learning_id, occurred_on)` on `learning_evidence`

Do not enforce one evidence row per journal entry. One entry can mention multiple learnings or multiple polarities.

## API

Add endpoints under `/api/learnings`.

```text
GET    /api/learnings?status=active
POST   /api/learnings
GET    /api/learnings/{id}
PATCH  /api/learnings/{id}
DELETE /api/learnings/{id}
POST   /api/learnings/{id}/evidence
PATCH  /api/learnings/{id}/evidence/{evidence_id}
DELETE /api/learnings/{id}/evidence/{evidence_id}
```

`DELETE /api/learnings/{id}` archives the learning.

List response should include counts by polarity so the page can render cards without fetching every detail row:

```json
{
  "id": "learning-id",
  "title": "Don't put a high bar to start",
  "lesson": "A 30 minute start is still useful momentum.",
  "trigger_pattern": "Waiting for a perfect 1 hour session.",
  "reframe": "Starting small beats skipping.",
  "jarvis_reminder": "Suggest a 30 minute recovery block when a planned block slips.",
  "tags": ["focus", "planning"],
  "status": "active",
  "evidence_counts": {
    "followed": 7,
    "drifted": 3,
    "noticed": 2
  },
  "created_at": "...",
  "updated_at": "..."
}
```

Detail response includes recent evidence ordered newest first.

## Journal Extraction

Extend journal extraction so reflection text can produce learning suggestions.

V1 should reuse the existing suggestion review flow instead of auto-creating learnings.

Add suggestion types:

- `learning`: proposed new learning.
- `learning_evidence`: proposed evidence attached to an existing learning.

For a new learning suggestion:

```json
{
  "type": "learning",
  "body_text": "Don't put a high bar to start",
  "parsed_data": {
    "title": "Don't put a high bar to start",
    "lesson": "A 30 minute start is still useful momentum.",
    "trigger_pattern": "Waiting for a perfect 1 hour session.",
    "reframe": "Starting small beats skipping.",
    "jarvis_reminder": "Suggest a shorter block before abandoning the task.",
    "tags": ["focus", "planning"]
  }
}
```

For evidence on an existing learning:

```json
{
  "type": "learning_evidence",
  "body_text": "Skipped because there was no full hour.",
  "parsed_data": {
    "learning_id": "learning-id",
    "polarity": "drifted",
    "summary": "Skipped because there was no full hour.",
    "quote": "only 1 hour sessions or more are meaningful"
  }
}
```

Acceptance behavior:

- Approving `learning` creates a `Learning`.
- Approving `learning_evidence` creates a `LearningEvidence`.
- Dismissing respects the existing suggestion status flow.

Do not auto-create or auto-attach evidence without review in V1. This keeps misread journal moments from polluting the user's durable self-knowledge.

## AI Matching Rules

When extracting from journal entries, pass active learnings into the extraction context:

```text
Active learnings:
- id
- title
- lesson
- trigger_pattern
- reframe
- recent evidence examples
```

The model may suggest evidence when the entry clearly matches an existing learning.

Polarity rules:

- `followed`: user acted in line with the learning or used the reframe.
- `drifted`: user avoided, forgot, or acted against the learning.
- `noticed`: user observed the pattern without clear action.

Do not infer a learning from a single vague mood sentence. The suggestion should include concrete source text.

## Planner And Coaching Use

Active learnings should be available as read-only context to:

- day planner generation
- plan validation/course correction
- Today narration or future coaching surfaces

V1 use should be light:

- Mention a learning only when it directly matches the plan situation.
- Prefer the user's own evidence over generic advice.
- Avoid turning every drift into a warning.

Example planner use:

```text
If a 90 minute focus block was missed, Jarvis may suggest:
"You have a learning that shorter starts work better than waiting for ideal focus. Want to put a 30 minute recovery block at 4:30?"
```

## Error Handling

- If learning suggestion materialization fails, keep the suggestion pending and show the existing error path.
- If a journal extraction cannot match a learning confidently, create a proposed `learning` suggestion instead of attaching evidence.
- Archived learnings should not be used in extraction/planner context.
- Evidence must be scoped by `user_id` even though it belongs to a learning.

## Testing

Backend:

- CRUD for learnings.
- Evidence CRUD and count aggregation.
- Archive hides learning from active list.
- Suggestion approval materializes `learning`.
- Suggestion approval materializes `learning_evidence`.
- Journal extraction prompt includes active learnings.
- Planner context reads active learnings only.

Frontend:

- Reflect nav includes Learnings.
- Learnings page renders empty state.
- Learning cards show counts.
- Selecting a learning shows split evidence sections.
- Create/edit/archive flows call API.
- Suggested learning/evidence cards are visible through the existing bell review flow, if type rendering needs special handling.

Manual smoke:

1. Create a learning manually.
2. Add one followed, one drifted, and one noticed evidence item.
3. Confirm counts update on the list.
4. Write a journal entry that matches the learning.
5. Extract insights and approve the proposed evidence.
6. Confirm it appears on the learning detail.

## Deliberate Simplifications

- No separate limiting-belief model. Use `trigger_pattern` and `reframe`.
- No confidence scoring. Use reviewed suggestions.
- No auto-materialization from journal. User approval keeps the memory clean.
- No planner enforcement. Planner only receives context.
- No analytics dashboard. Counts and evidence lists are enough for V1.

