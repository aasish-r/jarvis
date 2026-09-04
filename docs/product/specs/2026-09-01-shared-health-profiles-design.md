# Shared Health Profiles

## Intent

Let a Jarvis account owner share their health profile with selected existing Jarvis users. The owner retains control; collaborators can only do the work their assigned health role permits. This supports partners and other trusted people without turning Jarvis into a household account or mixing anyone’s personal data.

The initial value is simple: a trusted contributor can immediately log a factual health observation for an owner who does not use Jarvis regularly. The owner sees who added it, and the record is available to that owner’s existing health AI context and visit brief.

## Decisions confirmed with the user

- Each person creates and owns their own Jarvis account from day one.
- The account owner decides who has access and at which level.
- Contributions are immediately visible and feed the owner’s health AI and visit briefs by default.
- Every contributed record visibly identifies who added it.
- Health data remains isolated to its owner’s Jarvis context; sharing health access never shares journals, tasks, planner data, notifications, or another user’s AI context.

## Scope

### Owner flow

1. From Whole Health, the owner opens **Manage access**.
2. They invite an existing Jarvis user by email and choose a role.
3. An invitation is pending until the invited user accepts it. The owner may cancel it.
4. The owner can later change a role or revoke access. Revocation immediately removes health API and UI access; it does not delete authored records from the owner’s timeline.

### Collaborator flow

1. An invited user accepts a health-profile invitation.
2. Health navigation gains a compact profile switcher only when they have more than one accessible profile. It clearly names the profile owner.
3. Within a selected shared profile, the collaborator sees only the owner’s Physical Health, Mental Health, Whole Health, and eligible visit-brief surfaces.
4. New entries are saved immediately against the selected profile owner and show `Added by <collaborator>` in the timeline and issue detail. Self-authored entries show `Added by you`.

### Roles

| Role | May view health records | May add observations | May edit/delete records | May create/edit visit briefs | May manage access |
| --- | --- | --- | --- | --- | --- |
| Viewer | Yes | No | No | No | No |
| Contributor | Yes | Yes | No | No | No |
| Manager | Yes | Yes | Yes | Yes | No |
| Owner | Yes | Yes | Yes | Yes | Yes |

Managers may edit health data but cannot invite, change roles, or remove people. The owner remains the only access administrator.

## Product boundaries

- This is health-only sharing in the first release. Period records, attachments, journal-derived health suggestions, outbound Telegram, profile demographics, and AI-generated Journal records remain owner-only.
- A contributor’s direct observation uses the existing health quick-log review form. It is not an AI-derived observation and does not need an additional owner-confirmation step.
- The existing automatic issue matching and merge review continue to run within the owner’s health history. They never match across profiles.
- Existing visit briefs remain patient-reported documents. Contributor attribution is visible in Jarvis’s record UI, but is not inserted into the clinician-facing prose in this first release.
- Owner-created health records keep their present behavior. Historical records are backfilled as authored by the profile owner.
- No new advice, diagnosis, causality claims, or treatment recommendations are introduced.

## Data and authorization design

Keep existing health rows owned by `health_issues.user_id`, `health_occurrences.user_id`, and related records. That `user_id` remains the profile owner. Do not create a second copy of any health data.

Add:

```text
health_profile_access
  id
  owner_user_id       -> users.id
  member_user_id      -> users.id
  role                -> viewer | contributor | manager
  status              -> pending | active
  invited_at, accepted_at, revoked_at
  unique(owner_user_id, member_user_id)

health_occurrences.recorded_by_user_id -> users.id
```

`recorded_by_user_id` is immutable after creation and is populated from the authenticated actor. The migration backfills it from the occurrence’s existing `user_id`.

The health authorization service takes `(actor_user_id, profile_owner_id)` and returns one of `owner`, `viewer`, `contributor`, `manager`, or no access. Every health route resolves this before reading or writing. List/detail responses include safe author display data for each occurrence; they do not expose unrelated profile fields.

The active profile is an explicit client route/query state, not a sticky global setting. Each request passes `profile_user_id` only when acting on another accessible account. The backend ignores client-provided author identity and uses the authenticated user.

The owner’s health AI reads the same owner-scoped health tables, so contributor entries are included naturally. No actor’s own AI jobs read another owner’s records. Journal extraction remains confined to its author/owner and cannot create records in a shared profile.

## API shape

Add owner-only endpoints to list, invite, update role, cancel pending, and revoke health access. Invitation lookup is by existing account email; return a generic success response to avoid disclosing whether an unknown email has an account.

Add a recipient endpoint to list and accept the recipient’s pending invitations. The accepted shared-profile list is available to eligible health UI routes.

For the existing health endpoints, add optional `profile_user_id`. The authorization service determines the effective owner and enforces the action role. All create and mutation calls write `user_id = effective_owner_id`; creation additionally writes `recorded_by_user_id = current_user.id`.

## UI

The mockup is [2026-09-01-shared-health-profiles-mockup.html](../mockups/2026-09-01-shared-health-profiles-mockup.html).

- Owner management is a quiet, dedicated **People with access** panel linked from Whole Health; it is not placed inside every issue card.
- The selected profile is always named in the page eyebrow and quick-log form to prevent accidental writes to the wrong person.
- Author attribution uses plain factual copy: `Added by Aram · based on Maya’s message`, never a clinical or diagnostic label.
- On mobile, the profile selector and management card stack above the timeline. All permission controls have explicit names and keyboard focus.

## Validation and errors

- Reject self-invitations, duplicate active/pending invitations, invalid roles, and all mutations to a profile without sufficient access.
- A revoked, pending, or never-accepted member receives `404` for profile-scoped health resources to avoid confirming profile existence.
- The owner cannot be removed and cannot transfer ownership in this release.
- If a collaborator loses access while a form is open, saving fails with a clear `Access changed. Choose another profile.` message and preserves the unsaved form fields.
- Existing owner-only routes continue to behave exactly as before when `profile_user_id` is absent.

## Acceptance criteria

1. An existing account owner can invite another existing user, select a role, cancel an invitation, alter a role, and revoke access.
2. An invitee has no profile access until acceptance; after acceptance, their accessible profile is selectable in health surfaces.
3. Viewer, contributor, manager, and owner permissions match the role table for every read and mutation endpoint.
4. A contributor can create an immediately visible health occurrence for the selected owner; it appears in that owner’s AI health context and visit-brief source data.
5. Owner and permitted collaborators can see the record author on the timeline/detail; an actor cannot forge this attribution.
6. A user’s own Journal, Planner, bell, Telegram, profile details, and AI context never include another owner’s health records.
7. Existing single-user health flows, issue merge behavior, and historical data remain intact.

## Verification plan

- Backend service and router tests for each role, invitation lifecycle, cross-profile denial, immediate contributor write, immutable attribution, and owner-only AI/read scope.
- Migration test covering historical backfill and constraints.
- Frontend tests for access management, invitation acceptance, profile selection, author attribution, and permission-gated actions.
- Authenticated local browser checks for owner and contributor accounts: invitation acceptance, contributor quick-log, owner attribution view, revocation, empty/shared states, desktop and mobile.

## Deferred

- Sharing period data and attachments.
- Owner approval queues for contributor entries.
- Notifications, Telegram capture, or alerting for collaborators.
- Inviting people who do not yet have a Jarvis account.
- Ownership transfer, group/household profiles, and clinician-specific sharing links.
