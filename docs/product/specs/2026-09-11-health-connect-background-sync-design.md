# Health Connect background auto-sync

## Intent

Make the existing automatic Health Connect sync actually run. The 15-minute background job
already attempts it, but it is gated on Android's background-read permission, which the app
declares yet never requests, and the card never shows. The result: steps, periods, and workouts
only import when the user taps manual sync. This change requests and surfaces that permission
without changing the schedule.

## Flow

- On connect, Android requests the four foreground reads plus
  `android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND` when the device reports
  `FEATURE_READ_HEALTH_DATA_IN_BACKGROUND`.
- Once foreground reads are granted, the card shows `Automatic sync is off. Allow background
  access.` with an `Allow background access` action until the background permission is granted.
- After the grant, the card shows `Automatic sync is on.` and the existing 15-minute
  `WellbeingSyncJobService` includes the Health Connect upload.
- Manual sync and the app-usage sync are unchanged and still require only the foreground reads.

## Validation and errors

- If the device does not expose the background-read feature, the permission is neither requested
  nor scheduled, and no background line is shown.
- If the user denies background access, background sync stays off, manual sync and usage sync keep
  working, and the card keeps the actionable state.
- If the permission is later revoked, the job skips Health Connect (retry-safe) rather than failing.
- The scheduling decision is `paired && featureAvailable && permissionGranted`.

## Non-goals

- No change to the 15-minute cadence, no new daily or alarm-based schedule.
- No new dependency, no WorkManager, no backend or frontend change.
- No requested history of previously imported data.

## Acceptance criteria

1. The permission request includes the background-read permission only when the feature is
   available, alongside the four read permissions.
2. The background job runs the Health Connect upload only when the feature is available and the
   permission is granted.
3. The Health Connect card shows an off state and an actionable grant control when reads are
   granted but background access is not, and an on state once granted.
4. A device without the feature shows neither the control nor the on/off line.
5. Manual sync behavior is unchanged and works with foreground reads alone.
