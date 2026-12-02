# The Assistant logs health episodes, and nothing else in health

Status: accepted (#555 T10). Narrows the read-only health stance of #302 (T3).

## Context

#302 gave the Assistant an owner-only read of the health record (`health.summary`)
and deliberately no write: the record was changed in the Whole Health UI, whose
"+ Log concern" box was how an episode got recorded. #555 replaced that UI with one
Health page that has no capture box ("Writing stays in the Conversation",
ADR-0061). Without a write, telling Jarvis "my back hurt again today, about 6/10"
recorded nothing, and the page had no other way in.

## Decision

- **One write: `health.log_episode`.** The Assistant may record an episode of a
  condition on the chatting user's own record, creating the condition when none
  matches. It rides the domain's quick-add path (`service.create_occurrence`), so
  exact/alias matching, similarity, auto-merge and the review candidate are the
  domain's rules, not a second set. A review candidate records nothing; the tool
  result names the candidate and the owner's answer (`issue_id`, or
  `merge_resolution: "separate"`) records it.
- **Owner-only, like `health.summary`.** The chatting user is both owner and actor.
  No shared-profile grant, `resolve_health_profile` or consent path is consulted,
  so a viewer, contributor or manager of someone else's record writes only to
  their own.
- **An ordinary personal logging write.** `write` scope: it applies at once and
  the receipt (condition and day) offers Undo. Undo deletes the episode, reverses
  an auto-merge it caused, and deletes a condition the call created when nothing
  else uses it.
- **Nothing else.** Editing or deleting episodes, resolving, merging, visit briefs,
  sharing and cycle data stay on the Health page and are not Assistant writes.

## Consequences

- `coverage.py` lists `health` with `primary_write="health.log_episode"`.
- The `health` tool allowance grows by the new tool's size (ADR-0042 budget).
- The first logged episode may carry the `episode_report` reply tip again.
