# Deep Health Tracker V1 Design

**Date:** 2026-07-25
**Status:** Approved for specification review
**Scope:** Personal-use physical and mental issue tracking from journal extraction and direct quick logs

## Purpose

Jarvis currently tracks workouts, nutrition, focus, meditation, and related activity, but it does not preserve general physical or mental health issues such as:

- Legs swelling after trekking, with photos
- Constipation lasting four days
- Headaches recurring across a month
- Anxiety or feeling close to tears

V1 adds trustworthy issue capture, separate Physical and Mental histories, basic menstrual bleeding context, and doctor-visit briefs. It records what the user reported. It does not diagnose conditions, infer causes, recommend treatment, interpret images, or claim that periods caused an issue.

## Product boundaries

### Included in V1

- Physical and mental health issue capture from journal entries
- Mandatory user confirmation for journal-derived health observations
- Direct-save quick logs on Physical and Mental Health pages
- Optional severity or intensity, duration, date or stated range, context, notes, and images
- Separate Physical and Mental issue histories
- Editable issue categories and conservative issue merging
- Basic daily menstrual bleeding and flow logging
- Factual period-overlap markers in both histories
- Descriptive counts such as “headache reported on 20 days last month”
- User-configured, editable doctor-visit briefs
- Printable briefs that can be saved as PDF

### Deferred

- Combined Physical and Mental Health page or combined history
- Doctor profiles, contact information, appointment management, referrals, or prescriptions
- Direct sharing with doctors or clinician portals
- Diagnoses, symptom checking, causal claims, or treatment advice
- Image analysis
- Medical report or lab ingestion
- Improvement scoring or correlations with workouts and actions
- Fertility, pregnancy, ovulation, or cycle predictions
- Public or multi-user health-safety escalation features

## Information architecture

Physical and Mental Health remain separate. Their histories must remain separate until the pages themselves are intentionally merged.

### Physical Health

The existing Fitness page becomes the Physical Health surface while retaining its route and current fitness functionality.

Tabs:

1. **Fitness** — existing workouts, nutrition, weight, and fitness views
2. **Issues** — physical quick log and physical issue history
3. **Period** — daily bleeding and flow log

### Mental Health

Tabs:

1. **Focus** — existing focus-coach experience
2. **Issues** — mental quick log and mental issue history

Each Issues tab has its own **Prepare visit brief** action. There is no combined Health History destination in V1.

## Core records

### Health issue

A durable, user-facing grouping for occurrences of the same issue.

Fields:

- ID and user ID
- Domain: `physical` or `mental`
- Canonical display name
- Primary category
- Aliases
- Optional merge destination
- Created and updated timestamps

The issue name is primary. Category is an editable grouping aid, not a diagnosis.

### Health occurrence

One user report about a health issue.

Fields:

- ID, user ID, and issue ID
- Start date
- Optional end date when the user explicitly states a range
- Optional time or duration
- Optional user-rated severity or intensity from 1 to 10
- Optional body area for physical issues
- Optional effect on movement, sleep, work, or daily activity
- Accompanying symptoms or feelings
- Suspected trigger or context, labelled as the user’s observation
- Things tried and reported response
- Free-text note
- Source type: direct quick log or confirmed journal extraction
- Optional source journal entry and preserved excerpt
- Attachments
- Created and updated timestamps

Blank fields mean “not recorded,” not “none.”

### Menstrual bleed day

One user-local calendar day with:

- Date
- Flow: `spotting`, `light`, `medium`, or `heavy`
- Optional note

Selecting “No bleeding” removes any existing bleed record for that date.

Period tracking is visible when the existing profile field `sex_at_birth` is `female`. It is hidden for `male`, `other`, or unspecified values. V1 does not add a separate period opt-in or infer fertility information.

### Visit brief

A saved configuration and generated snapshot for a doctor visit.

Fields:

- Domain: physical or mental
- User-provided title or recipient text
- Optional appointment date
- Selected issue IDs
- Date range
- Inclusion settings for period overlap, interventions, excerpts, and images
- Optional “What I want help with” note
- Generated summary content
- Created and updated timestamps

V1 does not create a Doctor record. A title such as “Dr Mehta — GI follow-up” is plain recipient text on the brief.

## Categories

Each issue has one primary category. Users may change it during confirmation or from issue history.

### Physical

- Pain
- Digestive
- Breathing
- Skin
- Neurological
- Sleep and energy
- Reproductive and period
- Other

### Mental

- Anxiety and stress
- Mood and emotions
- Sleep
- Energy and motivation
- Attention and thought
- Other

The same issue can be included in multiple visit briefs without duplicating its occurrences.

## Capture flows

### Journal extraction

1. The user writes and saves a dated journal entry.
2. Existing journal extraction identifies possible physical and mental health observations.
3. Every observation becomes a draft suggestion. No health occurrence is created yet.
4. The review card shows:
   - Original journal excerpt
   - Proposed issue name and category
   - Date or explicitly stated range
   - Only the severity, duration, context, or related details actually present
   - Explicit indications such as “severity not stated”
5. The user selects **Confirm**, **Edit details**, **Merge**, or **Dismiss**.
6. Confirming creates or attaches an occurrence to the selected issue.

Re-extracting an edited journal entry may reconcile unconfirmed drafts, but it must not silently change or delete confirmed health history.

### Direct quick log

Physical and Mental Issues tabs each start with a progressive quick log:

1. A single sentence input:
   - Physical: “What are you noticing?”
   - Mental: “How are you feeling?”
2. Optional chips for date, severity or intensity, duration, image, and context
3. An expandable **More details** section for the remaining occurrence fields
4. A direct **Save issue** or **Save feeling** action

Direct logs do not create confirmation cards because the user is explicitly recording the issue.

Severity and mental intensity use the same optional integer scale: 1 means minimal and 10 means the worst the user can personally imagine. The UI always displays the endpoints; it does not translate ratings into clinical labels.

While the user types, Jarvis may offer an existing issue with exact or alias-based matching. Selecting it attaches the occurrence immediately. Ignoring it creates a new issue without another confirmation step.

Only case and whitespace normalization may auto-attach an exact name. Fuzzy similarity never auto-merges health data.

If saving fails, the entered content remains in the form and the user can retry. A failed attachment upload must not discard the text occurrence.

### Image handling

V1 reuses the existing signed-upload, finalize, thumbnail, and lightbox behavior.

- Images belong to occurrences, not globally to an issue or doctor.
- Each image may have an optional caption or body-area note.
- Deleting an occurrence removes its attachment ownership and stored object safely.
- Images are never interpreted by AI in V1.
- Images are excluded from visit briefs unless the user explicitly selects them.

## Issue history

Each Issues tab contains:

- A compact date-range control
- Domain-specific category chips
- One card per issue
- A **Prepare visit brief** action

An issue card shows:

- Canonical issue name
- Primary category
- Unique reported-day count for the selected range
- Latest reported date
- Longest explicitly covered or observed run when useful
- Factual overlap with recorded bleeding when applicable

Expanding a card reveals the dated occurrences, journal excerpts, images, and edit or delete controls.

## Counting and runs

All calculations use the user’s local calendar dates.

- Multiple occurrences on one date count as one reported day.
- Every occurrence remains visible even when its date is already counted.
- An explicitly stated date range covers each calendar day in the range.
- An issue marked “ongoing” does not automatically cover future days. The user must report it again or provide an updated range.
- Adjacent covered dates may be described as an **observed run**.
- The UI never calls a derived run a medical episode.
- Visit briefs disclose that reported-day counts may not include days when the user experienced an issue but did not record it.

## Merge behavior

Merge combines issue labels while preserving every occurrence.

### Sources of a merge

- A journal confirmation card may offer **Merge with existing issue**.
- An existing issue card may offer **Merge with another issue**.
- Direct quick logs use existing-issue suggestions but never force a merge.

### Merge flow

1. Show candidate issues from the same domain only.
2. For each candidate, show its category, first and latest report dates, reported-day count, and recent excerpts.
3. The user selects the destination issue.
4. If names or categories differ, the user chooses the surviving canonical name and category.
5. A final confirmation explains that the reports will be organized together.
6. The source issue is marked as merged into the destination.
7. Its old name becomes an alias for future exact or alias-based suggestions.

Physical and mental issues cannot be merged with each other.

### Preservation and reversal

A merge does not rewrite occurrence text, dates, severity, context, images, source links, or timestamps. The source issue and original occurrence associations remain recoverable so the merge can be reversed.

Two occurrences on the same day remain separate. Reported-day counts use unique dates so duplicates do not inflate the summary. Only an exact duplicate produced from the same source extraction may be discarded.

Merging “headache” with “migraine” means only that the user chose to organize the reports together. It is not a diagnosis.

## Period tracking and overlap

The Period tab provides a date strip and one daily flow selector:

- No bleeding
- Spotting
- Light
- Medium
- Heavy

It supports past-day corrections and an optional note. It does not predict future periods.

Period overlap is calculated when an issue history or visit brief is read. It is not copied onto occurrences. Correcting a bleed day therefore updates every affected view.

Examples:

- “4 of 7 abdominal-pain reported days overlapped with recorded bleeding.”
- “Anxiety was reported on 3 recorded bleed days.”

The UI states overlap only. It never claims that menstruation caused the issue.

## Visit briefs

Physical and Mental visit briefs are created independently from their respective histories.

### Builder

The user selects:

- Optional recipient or brief title
- Optional appointment date
- Date range
- Issues to include
- Whether to include period overlap
- Whether to include things tried and reported responses
- Whether to include selected journal excerpts
- Whether to include explicitly selected images
- Optional “What I want help with” note

### Generated brief

The editable output is assembled deterministically from confirmed records. V1 does not ask an LLM to infer a medical narrative. It contains:

- Brief title and date range
- “Patient-reported” source label
- User’s “What I want help with” note
- One section per selected issue
- First and latest report dates
- Unique reported-day count
- Observed runs
- Severity or intensity range only when recorded
- Accompanying issues or feelings
- Things tried and reported response
- Factual period overlap when selected
- Selected excerpts or images
- A missing-data note

The brief can be printed or saved as PDF. Nothing is directly shared from Jarvis in V1.

## Personal-use boundary

This V1 is designed for the current user’s personal use.

- It has no persistent urgent-help action.
- It performs no urgent-symptom or self-harm detection.
- It displays no crisis or emergency warning panels.
- Saving an entry does not notify another person.

These exclusions must be reconsidered before the tracker supports other users or becomes a public product.

Jarvis still avoids diagnosis, causal inference, treatment advice, and image interpretation because those would make the recorded history less trustworthy.

## Implementation boundary

The health tracker should be a small dedicated domain because mergeable issue identities, aliases, occurrence history, period overlap, and doctor-ready queries exceed the safe useful boundary of generic JSON events.

Reuse existing Jarvis capabilities:

- Dated journal storage and extraction
- Suggestion review and approval
- User-local date resolution
- Signed image upload, thumbnails, and lightbox
- Existing Physical/Fitness and Mental Health pages
- Existing warm typography, spacing, borders, chips, and narrow single-column layouts

Do not add:

- A second extraction pipeline
- A second image storage system
- A doctor or appointment subsystem
- A charting dependency
- A combined health dashboard
- A medical terminology or diagnostic coding framework

## Error handling and privacy

- Every read and mutation is scoped to the authenticated user.
- Attachment ownership is verified before linking or viewing.
- Confirmed occurrences are never modified by extraction retries.
- Merge operations are transactional and reversible.
- Deleting an occurrence cleans up its owned attachments.
- Visit-brief images require explicit inclusion.
- No health data is shared externally by this feature.
- Validation rejects invalid domains, categories, dates, date ranges, flow values, and out-of-range severity or intensity values.

## Verification requirements

### Backend

- Journal extraction creates health drafts without creating occurrences.
- Confirmation creates the expected issue and occurrence.
- Direct quick logs save without a suggestion.
- Exact and alias matching attach correctly.
- Fuzzy matching never auto-merges.
- Merge, alias preservation, and reversal preserve every occurrence.
- Multiple same-day reports count as one reported day.
- Explicit ranges and observed runs calculate correctly in the user timezone.
- Physical and Mental queries cannot leak into each other.
- Period corrections recalculate overlap.
- Attachment ownership and deletion are safe.
- Visit briefs include only selected data.
- Confirmed occurrences survive journal re-extraction.

### Frontend

- Physical Health exposes Fitness, Issues, and Period.
- Mental Health exposes Focus and Issues.
- Progressive quick logs retain content after a failed save.
- Journal health cards require confirmation.
- Merge comparison and canonical-name selection work.
- Histories filter by date and category.
- Expanded issues show occurrences, excerpts, and images.
- Period flow can be added, changed, and removed for a selected date.
- Visit-brief inclusion controls match the generated output.
- Printable output is readable without application navigation.

### Browser verification

Verify authenticated flows for:

- Physical quick log and history
- Mental quick log and history
- Journal-derived confirmation
- Issue merge and reversal
- Period logging and corrected overlap
- Visit-brief creation and print layout

The UI must retain the existing warm Jarvis visual language and work at desktop and mobile widths.
