# Health Connect activity calories implementation plan

**Spec:** `docs/product/specs/2026-09-06-health-connect-activity-calories-design.md`
**Mockup:** `docs/product/mockups/2026-09-06-health-connect-activity-calories-mockup.html`

1. Add failing Android checks for the active-calorie permission/payload and backend tests for storage, hybrid credit, fallback, dashboard, and deficit behavior.
2. Add the nullable daily activity column and Android daily aggregate; keep the sync payload backward compatible.
3. Reuse one fitness calorie-credit helper in dashboard and deficit reads. Update Physical labels/types without changing workout rows.
4. Build/install Android, verify permission-state UI, run focused backend/frontend tests and required linters/build, then browser-check Physical.
5. Commit scoped files, push, verify exact-SHA CI/deploy, sync on device, and inspect live rows and Physical output.
