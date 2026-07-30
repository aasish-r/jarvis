# Whole Health, issue resolution, and combined visit briefs

**Date:** 2026-07-30
**Status:** Ready for user review
**Companion mockup:** `docs/superpowers/mockups/2026-07-30-whole-health-combined-brief-mockup.html`

## Intent

Keep Physical and Mental Health issue capture and histories distinct, while letting the user review their health record together when preparing for care. An issue can stop being active without losing any of its history. A future appointment can use one user-controlled brief containing selected open concerns from both domains.

Jarvis records and organizes what the user reported. It may show factual date overlap, but does not diagnose, infer cause, assess treatment, or decide that an issue is medically resolved.

## User flows

### Resolve an issue after an appointment

1. From either issue detail/history, the user chooses **Mark as resolved**.
2. The issue becomes `resolved` with `resolved_at` set to the user's local current date. This is the user's organisational state, not a clinical outcome.
3. The issue leaves the default Open list and remains in a reachable **Resolved concerns** section/filter in its original Physical or Mental history.
4. Its occurrences, aliases, attachments, merge history, excerpts, prior briefs, and edit/detail routes remain available.
5. The user may choose **Reopen issue**, returning it to the Open list and clearing the resolved state.

No issue, occurrence, attachment, alias, or brief is deleted when resolving or reopening.

### Prepare the next appointment brief

1. From Whole Health or either Issues page, the user chooses **Prepare a visit brief** and can select **Combined**.
2. The builder lists every current Open issue, grouped as Physical concerns and Mental concerns, with its last recorded date.
3. Issues start unselected; the user selects the records appropriate to this appointment. At least one is required.
4. The existing date range, period overlap, interventions, excerpts, images, title, appointment date, and help-note controls remain available.
5. The generated brief groups selected issues under Physical Health and Mental Health, then summarizes only their confirmed records in the chosen range.
6. When selected records share dates, the brief may state that they were recorded in the same period. It must not state or imply that one caused the other.

Resolved concerns are excluded from the default picker so a future brief stays focused. They remain reachable through **Resolved concerns** and may be explicitly included from there when their history matters to the appointment.

### Whole Health review

Whole Health is a read-only, cross-domain timeline. It displays a user-selected date range of occurrences with issue name, domain, date, and recorded severity/context where present. Physical and mental event styling stays distinct. A factual observation card can name same-day or overlapping selected records, with language such as “both were recorded on 21 July.” It never makes causal or diagnostic claims.

## Data and API design

### Health issue lifecycle

Add to `HealthIssue`:

- `status`: `open` or `resolved`, default `open`
- `resolved_at`: nullable local date; required when status is `resolved`, null when `open`

Existing rows migrate to `open`. Issue identity and `domain` remain unchanged. Exact-match lookup and all merge operations remain same-domain and operate on Open destination issues only; resolving an issue is not a merge.

Issue list and detail responses expose `status` and `resolved_at`. Existing list endpoints default to `status=open`; a status filter supports `resolved` and `all`. Issue detail remains directly addressable for both statuses.

Add one user-scoped mutation for resolution and one for reopening. Each must verify ownership and reject writes through a merged source issue as existing occurrence writes do.

### Combined brief scope

Keep Physical and Mental as valid `HealthIssue.domain` values. Extend only the Visit Brief scope to `physical`, `mental`, or `combined`; existing briefs retain their current values.

For `combined`, selected issue IDs may belong to either domain but must all belong to the current user. Existing attachment and excerpt validation continues to require that each selected item belongs to one of those selected issues. The brief stores the selected IDs exactly as it does today; no join table or duplicate occurrence is needed.

List and route validation distinguish issue domains from brief scopes so `combined` can never be used to create or relabel a HealthIssue.

### Whole Health timeline

Add a read-only, authenticated timeline query scoped by user and date range. It joins existing occurrences to their issues and returns a small display projection:

- occurrence ID, issue ID/name, domain, start/end date, optional severity, and optional context
- current issue status, so resolved records can be labelled but not erased

Use the existing overlap rule for date ranges (`start_date <= to` and `coalesce(end_date, start_date) >= from`). No correlation, relationship, or AI-generated-insight table is introduced.

## UI

- Physical and Mental Issues tabs retain their existing quick-log forms and separate default histories.
- Each issue detail gets an Open/Resolved state control with a clear reopen action.
- A Resolved concerns affordance is visible rather than a hidden archive; resolved issues open in the same detail UI and retain their full occurrence history.
- Whole Health uses the established warm card-first shell and companion rail. It is a review surface, not a third place to edit issues.
- The combined brief builder groups checkboxes by domain and labels selected records by domain. It adds no diagnosis-oriented language.

## Non-goals

- No automatic resolution from lack of recent reports.
- No AI recommendation to resolve, merge, or include an issue.
- No automatic selection of sensitive issues in a combined brief.
- No causal correlation score, health diagnosis, treatment recommendation, clinician profile, or external sharing.
- No merge between physical and mental issues.

## Acceptance criteria

1. A user can resolve and reopen an owned issue without losing any related history or direct access.
2. Open and resolved issues remain visibly distinguishable in both domain histories.
3. A new combined brief lists all Open issues from both domains, requires deliberate issue selection, and permits an explicit resolved-history selection when needed.
4. A combined brief accepts only owned selected issues and produces separate Physical Health and Mental Health sections.
5. Existing physical and mental briefs remain valid and unchanged.
6. Whole Health can show owned physical and mental occurrences together for a date range while preserving domain labels and non-diagnostic wording.
7. Existing same-domain merge, direct quick-log, journal-confirmation, attachment, edit, and delete-occurrence behavior remains intact.
