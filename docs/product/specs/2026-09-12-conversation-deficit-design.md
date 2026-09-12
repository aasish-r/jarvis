# Conversation calorie deficit

## Intent

Let a user ask Conversation how their calorie deficit is going and receive the existing seven-day deficit calculation with a compact side-panel summary.

## Flow

1. The user asks about their calorie deficit.
2. Conversation calls `fitness.deficit` with the default `7d` window.
3. The capability reads `deficit_chart()` and returns its existing summary and points.
4. Conversation can state the result; the side panel shows total saved/over, estimated fat equivalent when available, and diet/activity contributions.

## Boundaries

- No new calorie calculation, API endpoint, database field, or migration.
- The existing incomplete-day rule remains authoritative; the view labels its result as based on fully tracked days.
- All reads remain scoped by `user_id` through `deficit_chart()`.

## Acceptance

- `fitness.deficit` is registered and routes from “calorie deficit”.
- It returns the existing seven-day series and a `fitness.deficit` View Reference.
- The registered view renders the supplied summary without another request.
