# Focus check-in scope

Labels: `wayfinder:grilling`
Status: closed
Blocked by: Start notification behavior

## Question

Which sessions receive an end-of-session check-in, and how should the two ratings and optional comment behave?

## Decisions so far

Only slots with `block_type="focus"` receive an end-of-session check-in. Task slots do not.

## Resolution

At the end of a focus slot, send a check-in notification that opens a compact reflection with a 1–5 **focus quality** rating, a 1–5 **work completion** rating, and an optional comment. Both ratings may be blank, and the user may save the reflection with only a comment or no values.
