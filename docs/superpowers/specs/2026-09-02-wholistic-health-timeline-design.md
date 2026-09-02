# Wholistic Health Timeline

## Intent

Make Wholistic Health the sole place to record and manage physical and mental concerns, period records, health sharing, and visit briefs. The default surface is a factual chronology that makes cycle timing legible at the moment a concern occurred.

## Approved experience

- Physical stays focused on fitness; Mental stays focused on focus. Their Issues/concerns tabs are removed.
- `/health` is the single health-management page. Its default timeline shows open-concern occurrences and compact period spans.
- A concern occurrence displays its source domain, severity, open status, and **Cycle at onset** when period data permits. The copy is explicitly either recorded or estimated and never asserts causality.
- A period is one compact span, not a feed item for every bleeding day. It shows dates and an optional flow summary.
- Resolved concerns leave the default timeline and are available through an Archive view/filter. Period spans remain in the default chronology.
- The header places a clean, labelled people icon beside **Your health record** for sharing. **Record period** and **Log concern** are the far-right actions. Filtering is in a separate control row, with a clear right-aligned Date range control.
- The approved visual reference is [2026-09-02-wholistic-health-timeline-mockup.html](../mockups/2026-09-02-wholistic-health-timeline-mockup.html).

## Period sharing

Period data is not inherited from general health access. Each active health-access member receives an independent `period_role` of `none`, `viewer`, `contributor`, or `manager`.

| Period role | Read period spans and cycle timing | Record start/end or flow | Correct/delete period records |
| --- | --- | --- | --- |
| None | No | No | No |
| Viewer | Yes | No | No |
| Contributor | Yes | Yes | No |
| Manager | Yes | Yes | Yes |
| Owner | Yes | Yes | Yes |

The owner sets this in Manage sharing at invitation time and can modify or revoke it later. It defaults to `none`. Health and Period dropdowns appear side-by-side for every invitation and active member. The shared-profile timeline includes period spans and cycle labels only when its period role permits viewing.

## Architecture and data

- Extend `HealthProfileAccess` with non-null `period_role`, default `none`, and validate the same role vocabulary as health access plus `none`.
- Reuse the existing `resolve_health_profile` boundary for general health roles. Add a narrow period authorization helper that resolves the effective profile owner and enforces the independent period action: view, add, or manage.
- Accept `profile_user_id` on period reads and mutations. Keep rows owned by the profile owner. Add immutable `recorded_by_user_id` to new period-cycle and bleeding-day rows, backfill it to the owner, and return safe author display data wherever a shared period record is shown.
- Timeline output gains compact period-span items and preserves occurrence items. Cycle labels are calculated for each occurrence at its onset date using the existing cycle service. Do not expose labels or period data to a shared profile without period-view permission.
- Keep direct period language: **During your recorded period**, **N days after your recorded period ended**, or **N days before your estimated next period**. Do not add named biological phases, ovulation/fertility inference, diagnosis, or causal interpretation.

## Errors and privacy

- A denied, revoked, pending, or non-period-authorized shared request returns the existing non-disclosing `404` behavior.
- If permission changes while a period editor is open, preserve entered data and show `Access changed. Choose another profile.` on save.
- Existing grants migrate to `period_role = none`; no historical period data is shared by upgrade.
- The owner remains the only person who may invite, alter grants, or revoke members.

## Acceptance criteria

1. `/health` alone manages concerns and period records; Physical and Mental no longer expose concern tabs.
2. Default timeline shows open occurrences plus compact period spans, with domain filtering and a visible Date range control.
3. Each eligible occurrence has accurate, plainly-labelled recorded/estimated cycle-at-onset text; missing data shows no invented phase.
4. Archive exposes resolved concerns without hiding periods from the default timeline.
5. Period access defaults to None, is independently configurable with View/Contributor/Manager, and is immediately enforced across shared API/UI reads and writes.
6. All timeline and period editor states clearly name the selected shared profile and respect its current permissions.

## Verification

- Backend tests: period-role migration default, all role/action combinations, cross-profile denial, revocation, timeline period-span composition, and no period leakage with `none`.
- Frontend tests: health-page default/open/archive filters, removal of legacy tabs, period span rendering, cycle labels, sharing-panel period role controls, and permission-gated shared actions.
- Authenticated browser checks: owner; viewer/contributor/manager shared profiles; invite, accept, change/revoke period grant; desktop/mobile; empty, populated, and archive states.

## Non-goals

- Fertility, ovulation, pregnancy, clinical advice, causal claims, or new AI interpretation.
- Sharing attachments, journal-derived suggestions, Telegram, Planner, Journal, or other non-health data.
