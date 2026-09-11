# Plan — Design System Migration

> Date: 2026-09-11
> Spec: [`2026-09-11-design-system-migration-design.md`](../specs/2026-09-11-design-system-migration-design.md)
> Mockup: [`2026-09-11-design-system-mockup.html`](../mockups/2026-09-11-design-system-mockup.html)

Each phase is one commit on branch `design-system-migration`. Every commit must pass `npm run lint`, `npm run typecheck`, `npm run build`, and its browser check before pushing.

---

## Phase 1 — Foundation (no existing UI changed)

**Files**

- `frontend/src/index.css` — token additions from spec §3.1.
- `frontend/src/ui/cn.ts`, `Button.tsx`, `IconButton.tsx`, `Card.tsx`, `Field.tsx`, `Chip.tsx`, `Text.tsx`, `Modal.tsx`, `Drawer.tsx`, `Popover.tsx`, `Menu.tsx`, `Toast.tsx`, `Banner.tsx`, `EmptyState.tsx`, `LoadingText.tsx`, `ProgressBar.tsx`, `Spinner.tsx`, `Divider.tsx`, `index.ts`.
- `frontend/eslint-rules/design-system.js` — the local plugin.
- `frontend/eslint.config.js` — wire plugin; `error` for `src/ui/**` + `src/pages/DesignSystem.tsx`; `off` allowlist override listing all currently-offending files.
- `frontend/src/pages/DesignSystem.tsx`; `frontend/src/App.tsx` — DEV-only route.
- `frontend/src/__tests__/ui-button.test.tsx`, `ui-chip.test.tsx`, `ui-modal.test.tsx`, `ui-toast.test.tsx`, `design-system-lint.test.ts`.
- `frontend/src/ui/README.md` — usage rules.
- `AGENTS.md` — design-system rule.

**Tests:** vitest component tests + ESLint `RuleTester`. `npm run lint` must pass with the allowlist.

**Browser check:** `/design-system` in DEV (desktop + mobile), a production build omits the route.

**Commit:** `feat(frontend): add design-system primitives, tokens, lint guardrails, and style guide`

---

## Phase 2 — Shell, nav, rail, widgets

Absorbs `components/pills/pillTokens.ts` into `Chip`; moves `LifeAreaChip`/`CaloriesChip` onto it.

**Files:** `AppShell.tsx`, `TopNav.tsx`, `VerbDropdown.tsx`, `BellDropdown.tsx`, `BellCard.tsx`, `NotificationsPanel.tsx`, `CompanionRail.tsx`, `RailWidget.tsx`, `RailEditMode.tsx`, `LifeAreaChip.tsx`, `CaloriesChip.tsx`, `pills/*`, all `widgets/*`, `lib/lifeArea.ts`.

**Remove from allowlist:** the above.

**Browser check:** Today, Journal, Goals rails; bell dropdown; widget edit mode; desktop + mobile.

**Commit:** `refactor(frontend): migrate shell, nav, rail, and widgets to design-system primitives`

---

## Phase 3 — Simple pages

**Files:** `pages/Login.tsx`, `Register.tsx`, `Today.tsx`, `Journal.tsx`, `Goals.tsx`, `Guidelines.tsx`, `Learnings.tsx`, `Limitations.tsx`, `Settings.tsx`, plus `ProfileForm`, `CreateGoalForm`, `GoalCard`, `GoalFilterBar`, `GuidelineCard`, `GuidelineModal`, `DateStrip`, `JournalCalendar`, `DailyReflection`, `WeeklyReflection`, `MonthlyReflection`.

**Remove from allowlist:** the above.

**Browser check:** login → Today → Journal → Goals → Guidelines → Learnings → Settings, empty + populated.

**Commit:** `refactor(frontend): migrate simple pages and forms to design-system primitives`

---

## Phase 4 — Tasks and planner

**Files:** `pages/Tasks.tsx`, `pages/Planner.tsx`, `TaskBoard.tsx`, `BoardColumn.tsx`, `TaskCard.tsx`, `TaskDetailModal.tsx`, `InlineTaskInput.tsx`, `TaskLinkPicker.tsx`, `TaskRail.tsx`, `JarvisTasksRail.tsx`, `BacklogPanel.tsx`, `UrgencySection.tsx`, `SkippedTasksSection.tsx`, `TimeGrid.tsx`, `TimeSlot.tsx`, `GridBlock.tsx`, `ProposedBlock.tsx`, `SlotEditor.tsx`, `ManualSlotPopover.tsx`, `PlannerHeader.tsx`, `PlannerSetupCard.tsx`, `PlanMyDayButton.tsx`, `PlanErrorCard.tsx`, `PlanLoadingOverlay.tsx`, `PlannerDistractionOverlay.tsx`, `ResizeHandle.tsx`, `DraggableTaskChip.tsx`.

**Remove from allowlist:** the above.

**Browser check:** Tasks board + list, planner grid, drag-to-schedule, slot editor, AI plan proposal, mobile.

**Commit:** `refactor(frontend): migrate tasks and planner surfaces to design-system primitives`

---

## Phase 5 — Health, fitness, mental, progress, charts

**Files:** `pages/Fitness.tsx`, `WholeHealth.tsx`, `HealthAccess.tsx`, `HealthVisitBrief.tsx`, `MentalHealth.tsx`, `SessionResolutionPage.tsx`, `Progress.tsx`; `Health*` components, `ProgressSidePanel`, `ProgressTransformationCalendar`, `MentalFocusDashboard`, comment components, `WeightChart`, `DietChart`, `DeficitChart`, `KcalChart`, `WorkoutHeatmap`, `viewComponents/*`.

Replaces default-palette day/domain colors with warm tokens or explicit `lifeArea` tokens.

**Remove from allowlist:** the above.

**Browser check:** Fitness, WholeHealth, HealthAccess, MentalHealth, Progress; charts and tooltips; empty + populated.

**Commit:** `refactor(frontend): migrate health, fitness, mental, and progress surfaces`

---

## Phase 6 — Overlay consolidation

Replace every bespoke overlay with primitives and delete the old code:

- **Modals → `Modal`:** `GuidelineModal`, `TaskDetailModal`, `FeedbackModal`, `SuggestionReviewModal`, `NextDayPlanningReviewModal`, `HealthMergeDialog`, `QuickAddModal`, `AttachmentLightbox` (media variant), Wellbeing wipe confirm, planner overlays.
- **Menus/popovers → `Popover`/`Menu`:** `SkipReasonPopover`, `DatePickerPopover`, `ManualSlotPopover`, `SlotEditor` (anchored-panel variant), `BellDropdown`, `VerbDropdown`, `StatusMenu`, pill dropdowns, `GuidelineCard` menu, chart tooltips, TopNav menus.
- **Toasts → `useToast`:** `OAuthCallbackToast`, `GoogleCalendarPanel` toast, Planner notification.
- **Drawers → `Drawer`:** `ViewPanel`.

**Browser check:** every migrated overlay: open/close, Escape, backdrop, focus trap/restore, scroll lock, mobile.

**Commit:** `refactor(frontend): consolidate modals, popovers, and toasts onto primitives`

---

## Phase 7 — Lock in

**Files:** `frontend/eslint.config.js` (delete allowlist), any residual offenders, `AGENTS.md` (final wording), `docs/product/project/PROJECT.md` (Key Decisions row).

**Verification:** `npm run lint`, `npm run typecheck`, `npm run build`; grep confirms zero default-palette/hex/arbitrary-size classes in `frontend/src`; full browser sweep of primary routes.

**Commit:** `chore(frontend): enforce design system globally and remove migration allowlist`

---

## Rollback

Each phase is a standalone revertible commit. `git revert <phase>` restores the prior implementation without touching the primitives or guardrails.

---

## Overlay consolidation status (2026-09-11)

**Done** (commits `b097e8b`, `3fc538f`, `ed544af`, `8278b1d`):

- **Modals → `Modal`**: `GuidelineModal`, `HealthMergeDialog`, `FeedbackModal`, `QuickAddModal`, `SuggestionReviewModal`, `NextDayPlanningReviewModal`, and the Wellbeing wipe confirm.
- **Floating toasts → `useToast`**: `OAuthCallbackToast` and the `GoogleCalendarPanel` toast (with undo/Reconnect).
- **Menus/popovers → `Popover`/`MenuItem`**: `StatusMenu`, `GoalFilterBar`, `GuidelineCard` actions, `SelectPill`, `GoalSelectPill`, `TopNav` verb dropdowns and user menu, the `BellDropdown` notification center, plus the cursor-anchored `SkipReasonPopover` and `DatePickerPopover` (via `Popover` coordinate mode).
- **Drawer**: `ViewPanel` now renders through `Drawer`.
- `Popover` gained coordinate mode, `panelRef`, `padded`, and hover passthrough; `Drawer` gained `testId`; `MenuItem` gained `selected`.

**Remaining specialized overlays** (token-clean, lint-passing; deliberately not on the primitives because they are not anchored menus/dialogs):

- `TaskDetailModal` — its header is an inline-editable field; `Modal`'s document-level Escape would fight the field's Escape-to-cancel.
- `SlotEditor` — takes an `anchorRect` (not an element) and owns a portal + flip; `ManualSlotPopover` — positions `absolute` within the time grid, not the viewport.
- Chart tooltips (`WeightChart`, `DietChart`, `DeficitChart`, `WorkoutHeatmap`) — follow data points, not an anchor.
- `IngredientEditor` autocomplete — an inline combobox list.

The `Modal`, `Popover`/`Menu`, `Drawer`, `Banner`, and `useToast` primitives are available and demonstrated at `/design-system`.



