# Health Connect background auto-sync implementation plan

**Spec:** `docs/product/specs/2026-09-11-health-connect-background-sync-design.md`
**Mockup:** `docs/product/mockups/2026-09-11-health-connect-background-sync-mockup.html`

1. Extend `tests/HealthConnectSyncTest.java` with the background permission value, request set,
   grant check, and on/off summary text.
2. Add `BACKGROUND_PERMISSION`, `permissionRequest()`, `hasBackgroundPermission()`, and
   `backgroundAccessSummary()` to `src/com/jarvis/wellbeing/HealthConnectSync.java`.
3. Add `backgroundFeatureAvailable()`, build the request set with the background permission, and
   tighten `canReadInBackground()` in `src/com/jarvis/wellbeing/HealthConnectApi.java`.
4. Add the background control and state to the Health Connect card in
   `src/com/jarvis/wellbeing/MainActivity.java`, and use the new request set on connect.
5. Update `README.md` Health Connect section.
6. Checks: compile and run the focused Java self-check, `cd mobile/android-wellbeing-app &&
   ./build.sh`, then install/verify the card states on device with `./qa.sh`.
