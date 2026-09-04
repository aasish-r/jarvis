# Scheduled Journal Extraction

**Date:** 2026-08-02  
**Status:** Superseded by [Journal next-day planning](2026-08-02-journal-next-day-planning-design.md)

> The approved design uses a 23:00 local extraction and a review-first tomorrow-planning handoff. This retained proposal must not be implemented.

## Decision

Jarvis performs one automatic, user-local extraction at **00:10** for the just-completed local calendar day. It reuses the existing Journal extraction, pending-suggestion review queue, and normal Telegram delivery for new suggestions. It does not extract on every autosave or create a new insight record.

00:10 is deliberate: 23:50 omits the last ten minutes of the day, while a later run delays next-day review. The existing 22:00 daily reflection remains unchanged: it is an end-of-day reflection snapshot, not the definitive extraction of a completed calendar day.

## User flow

1. The user writes normally. Today's Journal has no **Extract insights** control; autosave remains silent and makes no LLM call.
2. At 00:10 in the user's configured timezone, Jarvis finds the prior date's non-empty Journal entry.
3. If its extraction status is `pending` or `stale`, Jarvis runs the existing extraction pipeline with that entry's date, creating only reviewable suggestions.
4. On the following day, the existing bell/suggestions UI exposes those items. Selecting a suggestion opens its review modal.
5. If the user changes an already extracted entry, it becomes `stale`. On a selected past date, a quiet contextual action is available: **Extract now** for `pending`/`stale`, or **Retry extraction** for `failed`. Otherwise, the next eligible scheduled run refreshes it.

## Data and behavior

- `InputSource.extraction_status` gains `stale`; no migration is necessary because it is a string column.
- `upsert_entry` sets `stale` only when an existing extracted entry's text actually changes. New/never-extracted entries stay `pending`; unchanged autosaves do not alter status.
- The scheduler selects only `journal` entries belonging to the user for the immediately preceding local date, with non-whitespace content and status `pending` or `stale`.
- Extraction remains idempotent through the current suggestion judge: approved and dismissed suggestions are preserved, and only pending suggestions may be updated/replaced.
- Scheduled creation uses the same Telegram outbound behavior as manual extraction. The web bell's normal pending-suggestion count remains the in-app review signal; the user controls overnight interruption through their device notification settings.
- Job failures are logged per user and do not prevent subsequent users or existing daily/weekly/monthly reflection work.
- A user who writes after 00:10 can still extract manually. Automatic catch-up is intentionally not added in V1; it would need a clear rerun policy and would make “next-day” timing unpredictable.

## Bell review modal

The bell remains the only review inbox. It stays compact: one row per suggestion with type, source, short summary, and time. Selecting a row closes the dropdown and opens an accessible modal.

The modal shows the suggestion type, the editable “what Jarvis understood” summary, relevant parsed details, and Approve/Dismiss. Saving the summary continues to use the current reparse behavior. Type-specific structured fields stay read-only in this first pass: a generic editable field form would need separate validation contracts for meals, tasks, health, and other domains. Existing specialised routes (such as fitness meal review and health confirmation) remain available.

This replaces the dropdown's expanded detail panel; it is not a new review screen or Journal card.

## Journal extraction controls

The Journal is for writing, so today's editor has no manual extraction button. A selected earlier date exposes a small secondary action only when automation has not produced a usable result:

- `pending` or `stale`: **Extract now**
- `failed`: **Retry extraction**
- `extracted`: no action

This gives recovery and backfill a clear place without encouraging users to interrupt a current-day reflection. The action keeps current manual-extraction behavior, including its existing outbound policy.

## Non-goals

- No extraction on each keystroke, save, page load, or through a persistent today's-Journal button.
- No separate `insights` table, insight archive, notification type, Journal status card, or new review screen.
- No rescheduling UI, per-user cutoff preference, catch-up batch, or automatic re-extraction after 00:10.
- No change to 22:00 daily, weekly, or monthly reflection scheduling.
- No auto-approval or direct writes from AI-derived suggestions.

## Acceptance criteria

1. A non-empty `pending` Journal entry for the preceding local date is extracted once at 00:10 local time.
2. An entry edited after successful extraction becomes `stale`; an unchanged autosave does not.
3. An empty, missing, already extracted, or current-day entry is skipped.
4. Scheduled results are reviewable through the bell's modal and use normal Telegram delivery for newly created suggestions.
5. Manual extraction still works for any selected dated entry and preserves its existing behavior.
6. Per-user timezone boundaries, user scoping, audit logging, failure isolation, and daily/weekly/monthly reflection behavior remain intact.
7. Bell details no longer expand inside the constrained dropdown; review keeps focus within a dismissible modal and returns focus to the bell control.
8. Today's Journal has no extraction action; past entries offer a contextual manual action only for `pending`, `stale`, or `failed` extraction.
