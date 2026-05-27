# Phase 07 Plan 02: Guidelines Frontend End-to-End

> **STATUS: ARCHIVED — completed 2026-05-22**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-22-phase-07-guidelines-domain.md](../specs/2026-05-22-phase-07-guidelines-domain.md)

---

## Original Plan

---
phase: 07-guidelines-domain
plan: 02
type: execute
wave: 2
depends_on:
  - 07-01
files_modified:
  - frontend/src/api/guidelines.ts
  - frontend/src/hooks/useGuidelines.ts
  - frontend/src/pages/Guidelines.tsx
  - frontend/src/components/GuidelineCard.tsx
  - frontend/src/components/GuidelineModal.tsx
  - frontend/src/components/DowChipPicker.tsx
  - frontend/src/App.tsx
  - frontend/src/__tests__/Guidelines.test.tsx
autonomous: true
requirements:
  - GUIDE-01
  - GUIDE-02
  - GUIDE-03
  - GUIDE-04
must_haves:
  truths:
    - "Visiting /guidelines renders the page (header 'Guidelines' + '+ New guideline' CTA + filter pills `All · {N}` / `Budgets · {N}` / `Rules · {N}`)"
    - "When 0 guidelines exist, page shows the empty-state CTA card with both `+ Add a budget` and `+ Add a rule` buttons (UI-SPEC §Empty state)"
    - "Clicking `+ Add a budget` opens GuidelineModal kind-locked to time_budget (D-11) — kind tabs render but `Rule` tab is disabled"
    - "Clicking `+ Add a rule` opens GuidelineModal kind-locked to rule (D-11)"
    - "Clicking a card opens the modal in edit mode with all fields prefilled (D-11)"
    - "Clicking the soft/hard pill on a card flips is_hard optimistically and PATCHes /api/guidelines/{id} (D-08); on error the toggle reverts"
    - "Hard guidelines render with a 3px accent-red left border + 'hard' pill text in accent-red; soft guidelines render with 'soft' pill in muted neutral (UI-SPEC §Hard guideline emphasis, D-12)"
    - "DowChipPicker renders 7 toggleable chips in MTWTFSS order plus a shortcut row `Every day` / `Weekdays` / `Weekends` (D-13)"
    - "Modal Save runs client-side validation (target>0, dow not empty, protect_block end>start, rule type-required times) and shows inline red helper text under offending fields when invalid (UI-SPEC Validation errors)"
    - "Modal Save success calls createGuideline or updateGuideline, invalidates ['guidelines'] React Query, and closes modal (D-14, D-15)"
    - "Card overflow `⋯` exposes Edit + Archive; Archive triggers window.confirm; on confirm calls archiveGuideline (which DELETEs /api/guidelines/{id} → backend archives per D-09) and optimistically removes the card from the list (D-09)"
    - "useGuidelines hook returns {guidelines, loading, isError, refetch, create, update, archive} with optimistic updates for update + archive (D-08, D-14)"
    - "Filter pill row uses tokens `bg-bg-chip rounded-pill` container; active pill `bg-bg-card shadow-sm`; counts derived from list (UI-SPEC, supersedes CONTEXT D-10 stacked sections per UI-SPEC §Note on filter row vs CONTEXT D-10)"
    - "All new components use only Tailwind tokens from UI-SPEC §Color (no inline styles, no CSS files); page wrapper is `max-w-[640px] mx-auto` matching Goals.tsx convention"
  artifacts:
    - path: frontend/src/api/guidelines.ts
      provides: "listGuidelines / createGuideline / updateGuideline / archiveGuideline"
      exports: ["listGuidelines","createGuideline","updateGuideline","archiveGuideline"]
    - path: frontend/src/hooks/useGuidelines.ts
      provides: "React Query hook wrapping the 4 API calls + optimistic updates"
      exports: ["useGuidelines"]
    - path: frontend/src/pages/Guidelines.tsx
      provides: "Page shell, header, filter row, list, empty state"
      exports: ["Guidelines"]
    - path: frontend/src/components/GuidelineCard.tsx
      provides: "Card frame + soft/hard pill (D-08) + dow chips (16px display) + overflow menu"
      exports: ["GuidelineCard"]
    - path: frontend/src/components/GuidelineModal.tsx
      provides: "Create/edit modal kind-locked (D-11) with split form, kind-aware fields, hard toggle"
      exports: ["GuidelineModal"]
    - path: frontend/src/components/DowChipPicker.tsx
      provides: "7-chip dow toggle + shortcut row (D-13); supports compact (16px) display + interactive (32px) variants"
      exports: ["DowChipPicker"]
  key_links:
    - from: frontend/src/App.tsx
      to: frontend/src/pages/Guidelines.tsx
      via: "<Route path='/guidelines' element={<Guidelines />} />"
      pattern: "path=\"/guidelines\""
    - from: frontend/src/hooks/useGuidelines.ts
      to: frontend/src/api/guidelines.ts
      via: "useQuery + useMutation wrap the four named exports"
      pattern: "listGuidelines|createGuideline|updateGuideline|archiveGuideline"
    - from: frontend/src/components/GuidelineModal.tsx
      to: frontend/src/components/DowChipPicker.tsx
      via: "modal renders <DowChipPicker mask={...} onChange={...} size='lg' />"
      pattern: "DowChipPicker"
    - from: frontend/src/pages/Guidelines.tsx
      to: frontend/src/hooks/useGuidelines.ts
      via: "useGuidelines() returns guidelines + loading + create/update/archive mutations"
      pattern: "useGuidelines"
---

<objective>
Ship the `/guidelines` management page end-to-end on the frontend: API client + React Query hook with optimistic updates + page shell + GuidelineCard + GuidelineModal (kind-locked, split-form layout per UI-SPEC) + new DowChipPicker primitive (no in-repo analog) + frontend tests + App.tsx route.

Purpose: Deliver GUIDE-01..04 user-facing flows — declare time_budget guidelines (GUIDE-01), declare rule guidelines (GUIDE-02), mark soft/hard (GUIDE-03), edit/delete (GUIDE-04). Verification of paper.design conformance (GUIDE-06) is Plan 03's responsibility, but this plan must already use only the locked tokens documented in UI-SPEC §Color so Plan 03's Paper MCP pass is non-trivial.

Output:
- `/guidelines` route fully functional against Plan 01 backend
- All UI-SPEC State Inventory states implemented (empty, populated, hover, hard, loading, error, validation, optimistic toggle/archive)
- Vitest coverage for the modal validators, pill toggle, and archive confirm

UI-SPEC overrides CONTEXT D-10 on the layout (single combined list + filter row, not stacked sections); the override is sketch-validated. Backend semantics (D-01..D-09, D-14..D-17) remain as-is per CONTEXT.
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@.planning/phases/07-guidelines-domain/07-CONTEXT.md
@.planning/phases/07-guidelines-domain/07-PATTERNS.md
@.planning/phases/07-guidelines-domain/07-UI-SPEC.md
@.planning/phases/07-guidelines-domain/07-01-SUMMARY.md
@CLAUDE.md
@frontend/CLAUDE.md
@.claude/skills/sketch-findings-jarvis/SKILL.md

# Frontend analogs (read these before touching the matching new file)
@frontend/src/pages/Goals.tsx
@frontend/src/api/goals.ts
@frontend/src/hooks/useSettings.ts
@frontend/src/components/QuickAddModal.tsx
@frontend/src/components/InlineEdit.tsx
@frontend/src/App.tsx
@frontend/src/api/client.ts
@frontend/src/lib/queryClient.ts
@frontend/src/types/api.ts
@frontend/src/index.css
@frontend/src/__tests__/CreateGoalForm.test.tsx
</context>

<interfaces>
<!-- Types from Plan 01 (frontend/src/types/api.ts) — Plan 02 imports these directly. -->

```typescript
export type GuidelineKind = "time_budget" | "rule";
export type GuidelineStatus = "active" | "archived";
export type EffortCategory = "deep_work" | "errand" | "admin" | "creative" | "social" | "exercise";
export type RuleType = "no_meetings_before" | "no_meetings_after" | "protect_block";

export interface TimeBudgetParams {
  kind: "time_budget";
  category: EffortCategory;
  target_minutes: number;
  period: "daily" | "weekly";
}
export interface RuleParams {
  kind: "rule";
  type: RuleType;
  start_time?: string | null;
  end_time?: string | null;
}
export type GuidelineParams = TimeBudgetParams | RuleParams;

export interface Guideline { id, user_id, kind, is_hard, dow_mask, status, params, created_at, updated_at }
export interface GuidelineCreate { kind, params, is_hard?, dow_mask? }
export interface GuidelinePatch { kind?, params?, is_hard?, dow_mask?, status? }
```

API contract (Plan 01):
- `GET /api/guidelines` → `Guideline[]` (optional `?status=active`)
- `POST /api/guidelines` → `Guideline` (200)
- `PATCH /api/guidelines/{id}` → `Guideline` (partial, exclude_unset)
- `DELETE /api/guidelines/{id}` → `{ok: true}` (archives, NOT hard delete)

Vocabulary (LOCKED, D-06): `EFFORT_CATEGORIES = ["deep_work","errand","admin","creative","social","exercise"]` — copy verbatim from `frontend/src/components/QuickAddModal.tsx:7-14`.
</interfaces>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: API client + useGuidelines hook + DowChipPicker primitive</name>
  <files>
    frontend/src/api/guidelines.ts,
    frontend/src/hooks/useGuidelines.ts,
    frontend/src/components/DowChipPicker.tsx
  </files>
  <read_first>
    frontend/src/api/goals.ts,
    frontend/src/api/client.ts,
    frontend/src/hooks/useSettings.ts,
    frontend/src/lib/queryClient.ts,
    frontend/src/types/api.ts,
    frontend/src/components/QuickAddModal.tsx,
    .planning/phases/07-guidelines-domain/07-PATTERNS.md,
    .planning/phases/07-guidelines-domain/07-UI-SPEC.md
  </read_first>
  <behavior>
    - `listGuidelines()` GETs `/guidelines`; `createGuideline(payload)` POSTs; `updateGuideline(id, patch)` PATCHes; `archiveGuideline(id)` DELETEs.
    - `useGuidelines()` returns React Query data + 3 mutations (`create`, `update`, `archive`) with `update` + `archive` performing optimistic UI updates and reverting on error.
    - `DowChipPicker` accepts `{mask, onChange, size?: "sm" | "lg"}` — `lg` (32px) for modal interactive, `sm` (16px) for read-only display on cards. The `lg` variant exposes a shortcut row above the chips with `Every day` / `Weekdays` / `Weekends` (D-13).
  </behavior>
  <action>
    1. **`frontend/src/api/guidelines.ts`** — Mirror `frontend/src/api/goals.ts` shape verbatim. Import `api` from `./client` (default-exported axios instance) and types from `../types/api`. Export 4 named functions:
       - `listGuidelines(): Promise<Guideline[]>` — `api.get<Guideline[]>("/guidelines")`.
       - `createGuideline(data: GuidelineCreate): Promise<Guideline>` — `api.post<Guideline>("/guidelines", data)`.
       - `updateGuideline(id: string, patch: GuidelinePatch): Promise<Guideline>` — `api.patch<Guideline>(\`/guidelines/${id}\`, patch)`.
       - `archiveGuideline(id: string): Promise<void>` — `api.delete(\`/guidelines/${id}\`)`. Comment notes `// backend translates DELETE → archive (D-09)`.
       - No default export (matches `api/goals.ts`).
    2. **`frontend/src/hooks/useGuidelines.ts`** — Mirror `useSettings.ts` Query+Mutation+invalidation shape, expanded for 3 mutations with optimistic updates per CONTEXT D-08/D-14. Imports: `useMutation, useQuery, useQueryClient` from `@tanstack/react-query`; the 4 API functions; types `Guideline, GuidelineCreate, GuidelinePatch` from `../types/api`. Export `useGuidelines()` returning `{guidelines, loading, isError, refetch, create, update, archive}`:
       - `useQuery({ queryKey: ["guidelines"], queryFn: listGuidelines })` — relies on global `staleTime: 30s` from `queryClient` (no override per UI-SPEC + CONTEXT). `data: guidelines = []`.
       - Helper `invalidate = () => queryClient.invalidateQueries({ queryKey: ["guidelines"] })`.
       - `create`: `useMutation({ mutationFn: createGuideline, onSuccess: invalidate })` — return `mutateAsync`.
       - `update`: `useMutation({ mutationFn: ({id, patch}) => updateGuideline(id, patch), onMutate, onError, onSettled })`. `onMutate` cancels in-flight `["guidelines"]`, snapshots prev list, then `setQueryData(["guidelines"], (old) => old.map(g => g.id === id ? {...g, ...patch} : g))` — gives optimistic pill toggle (D-08). `onError` restores `prev`. `onSettled: invalidate`.
       - `archive`: `useMutation({ mutationFn: archiveGuideline, onMutate, onError, onSettled })`. `onMutate` snapshots, then `setQueryData(["guidelines"], (old) => old.filter(g => g.id !== id))` — optimistic remove. `onError` restores. `onSettled: invalidate`.
       - Return `{guidelines, loading: query.isLoading, isError: query.isError, refetch: query.refetch, create: create.mutateAsync, update: update.mutateAsync, archive: archive.mutateAsync}`.
       - Query key is plain `["guidelines"]` (no user scoping — JWT scopes server-side, per `useSettings.ts:9` precedent).
    3. **`frontend/src/components/DowChipPicker.tsx`** — New component, no direct in-repo analog (PATTERNS §"No Analog Found"). Constants at module top:
       - `const DOW_INDEX = ["M", "T", "W", "T", "F", "S", "S"] as const;`
       - `const SHORTCUTS = { "Every day": "MTWTFSS", "Weekdays": "MTWTF--", "Weekends": "-----SS" } as const;`
       - Props: `{ mask: string; onChange: (m: string) => void; size?: "sm" | "lg" }`. Default `size="lg"`.
       - `toggle(idx)` helper: split mask, flip char at idx between letter and `-`, join.
       - `lg` layout: shortcut row above (3 buttons styled `text-[12px] text-text-muted hover:text-accent-gold`); chip row with 7 buttons sized `w-8 h-8 rounded-full text-[11px]` (32px touch target per UI-SPEC §dow input). Active chip: `bg-accent-gold text-text-oncard-dark`. Inactive: `bg-bg-chip text-text-dim`. Each chip is a real `<button type="button">` (a11y per UI-SPEC).
       - `sm` layout: NO shortcut row; 7 chips sized `w-4 h-4 text-[10px]` (16px display per UI-SPEC §dow chips on cards). Active: `bg-accent-gold text-text-oncard-dark`. Inactive: `bg-bg-chip text-text-dim`. The `sm` variant should NOT respond to clicks (read-only display); set `pointerEvents: 'none'` via Tailwind `pointer-events-none` and `aria-hidden="true"` on the chip cluster wrapper.
       - Export named `DowChipPicker`.
       - Use only Tailwind tokens from `UI-SPEC §Color`. No inline styles, no CSS files (per `frontend/CLAUDE.md`).
  </action>
  <verify>
    <automated>cd frontend &amp;&amp; npx tsc -b --noEmit &amp;&amp; npm run lint -- --max-warnings 0 src/api/guidelines.ts src/hooks/useGuidelines.ts src/components/DowChipPicker.tsx</automated>
  </verify>
  <done>
    Three files compile under strict TS; ESLint clean; all 7 listed exports resolve.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: GuidelineModal + GuidelineCard components</name>
  <files>
    frontend/src/components/GuidelineCard.tsx,
    frontend/src/components/GuidelineModal.tsx
  </files>
  <read_first>
    frontend/src/components/QuickAddModal.tsx,
    frontend/src/components/DowChipPicker.tsx,
    frontend/src/types/api.ts,
    frontend/src/index.css,
    .planning/phases/07-guidelines-domain/07-UI-SPEC.md,
    .planning/phases/07-guidelines-domain/07-PATTERNS.md
  </read_first>
  <behavior>
    - `GuidelineCard` renders title + summary line (per UI-SPEC §Copywriting Contract — friendly category label, period-aware copy, dow_label rendering rules), 16px dow chips (read-only via DowChipPicker size="sm"), soft/hard pill button, kind-tag chip, and `⋯` overflow menu (Edit + Archive).
    - Hard guidelines (`is_hard === true`) get a 3px `accent-red` left border (UI-SPEC §Hard guideline emphasis).
    - Soft/hard pill is a real `<button>` with `aria-pressed={is_hard}`; click stops propagation (so the card click doesn't also fire) and calls `onTogglePill`.
    - Card click anywhere except pill/overflow opens edit modal (`onEdit`).
    - `GuidelineModal` opens kind-locked (D-11) with `kind` as a prop. Header shows `New time budget` / `New rule` / `Edit guideline` per UI-SPEC. Kind tabs render but the non-current kind is `disabled`. Save validates client-side and either calls `onSave(payload)` or shows inline errors.
  </behavior>
  <action>
    1. **`frontend/src/components/GuidelineCard.tsx`** — New component. Props: `{ guideline: Guideline; onEdit: () => void; onTogglePill: () => void; onArchive: () => void }`.
       - Friendly-label map for time_budget category (UI-SPEC Copywriting): `{deep_work:"Deep work", errand:"Errand", admin:"Admin", creative:"Creative", social:"Social", exercise:"Exercise"}`.
       - dow_label helper: returns `"every day"` for `MTWTFSS`, `"weekdays"` for `MTWTF--`, `"weekends"` for `-----SS`, otherwise comma-joined day names from active mask positions (mapping `M→Mon, T→Tue, W→Wed, T→Thu, F→Fri, S→Sat, S→Sun` by index).
       - Title text: time_budget → `${friendly} — ${target_minutes/60}h / ${period === "daily" ? "day" : "week"}` (round to 1 decimal). rule → per UI-SPEC table (`No meetings before {end_time}` / `No meetings after {start_time}` / `Protect {start_time}–{end_time}`).
       - Summary line: time_budget → `${period_capitalized} budget · applies ${dow_label}`. rule → `Scheduling rule · applies ${dow_label}`.
       - Outer card: `<div role="article" className={...}>` — base classes `bg-bg-card border border-border-default rounded-md p-4 cursor-pointer hover:border-accent-gold-soft transition-colors`. If `guideline.is_hard`, add `border-l-[3px] border-l-accent-red`. `onClick={onEdit}`.
       - Layout: row with title block on left, right cluster on right. Right cluster contains `<DowChipPicker mask={guideline.dow_mask} onChange={() => {}} size="sm" />` (read-only display), then the soft/hard pill `<button>`, then the `⋯` overflow `<button>`.
       - Soft/hard pill `<button type="button" aria-pressed={guideline.is_hard} title={guideline.is_hard ? "Soften to warning — AI plans that violate it will surface a warning, not a block." : "Make this a hard rule — AI plans that violate it will be rejected."} onClick={e => { e.stopPropagation(); onTogglePill(); }}>` with classes per UI-SPEC §Color reserved-for list — hard: `h-[22px] px-2 rounded-full text-[11px] tracking-[0.02em] bg-[rgba(194,90,62,0.10)] text-accent-red border border-accent-red`; soft: `h-[22px] px-2 rounded-full text-[11px] tracking-[0.02em] bg-bg-chip text-text-muted hover:bg-[rgba(194,90,62,0.10)]`. Label text `"hard"` or `"soft"`.
       - Kind-tag chip (small uppercase): `<span>` with classes `text-[10px] uppercase tracking-[0.06em] text-text-dim border border-border-default rounded-sm px-1`. Text `BUDGET` or `RULE`.
       - Overflow menu: `<button>` rendering `⋯`, `onClick={e => { e.stopPropagation(); setOpen(o => !o); }}`, `aria-haspopup="menu"`. When open, render a small dropdown with two `<button>`s: `Edit` (calls `onEdit()` then closes) and `Archive` (calls `onArchive()` then closes). Use `useRef` + outside-click-close pattern from `QuickAddModal.tsx:45-101` `SelectPill`.
    2. **`frontend/src/components/GuidelineModal.tsx`** — New component. Props: `{ open: boolean; mode: "create" | "edit"; kind: GuidelineKind; initial?: Guideline; onClose: () => void; onSave: (payload: GuidelineCreate | GuidelinePatch) => Promise<void> }`. Returns null when `!open`.
       - **Modal shell** — backdrop `fixed inset-0 bg-black/35 flex items-center justify-center z-50`, click backdrop closes (call `onClose`). Inner panel `bg-bg-card border border-border-default rounded-lg shadow-lg` with `style={{ width: "min(640px, 92vw)" }}` (UI-SPEC §Modal frame). Stop click propagation on inner panel.
       - **Escape-to-close** — `useEffect` keydown listener mirroring `QuickAddModal.tsx:177-183`.
       - **Header** — Fraunces 18px H2 with title from UI-SPEC `New time budget` / `New rule` / `Edit guideline` (mode + kind). `×` close button on right.
       - **Kind tabs** — Two pill-styled buttons (`⏱ Time budget`, `⛔ Rule`) — the non-current kind is `disabled` (D-11). Use the `pillIdle`/`pillActive` token classes from `QuickAddModal.tsx:16-19`. The currently-active tab uses `pillActive`; the disabled tab uses `pillIdle` + `opacity-50 cursor-not-allowed`.
       - **Form state** (`useState`):
         - For `time_budget`: `category` (default `"deep_work"` or `initial.params.category`), `target_minutes` (default 240 or initial), `period` ("daily"/"weekly"), `dow_mask`, `is_hard`.
         - For `rule`: `ruleType` (default `"no_meetings_before"` or initial), `start_time`, `end_time`, `dow_mask`, `is_hard`.
         - On open with `mode="edit"`, initialize from `initial.params` + `initial.dow_mask` + `initial.is_hard`.
       - **Field set per kind** (UI-SPEC §Layout & Component Inventory):
         - **time_budget fields**: 
           - Category — `<select>` listing the 6 EFFORT_CATEGORIES with friendly labels (display text), value = canonical key per D-06. Label `Category`.
           - Period tabs — Daily / Weekly buttons styled with `pillIdle`/`pillActive`.
           - Target — `<input type="number" min="0.25" step="0.25">` rendering hours (convert to/from `target_minutes` via `*60` round); suffix copy `hours per day` or `hours per week` mirroring period.
           - dow input — `<DowChipPicker mask={dow_mask} onChange={setDowMask} size="lg" />`.
           - Hard toggle — switch row labeled `Make this a hard rule` with helper `AI plans that violate it will be rejected (vs warned).`
         - **rule fields**:
           - Rule type tabs — three pills (`No meetings before` / `No meetings after` / `Protect block`).
           - Time inputs — adapt to type: for `no_meetings_before` show single `<input type="time">` labeled `Cutoff time` bound to `end_time` (helper `No meetings will be scheduled before this time.`); for `no_meetings_after` show single `<input type="time">` labeled `Cutoff time` bound to `start_time` (helper `No meetings will be scheduled after this time.`); for `protect_block` show pair `Start` / `End` (helper `Block this window from being scheduled over.`).
           - dow input — `<DowChipPicker mask={dow_mask} onChange={setDowMask} size="lg" />`.
           - Hard toggle — same as time_budget.
       - **Validation** (UI-SPEC Validation errors + D-04):
         - time_budget: `target_minutes > 0` → else inline `Set a target greater than 0.` under target field. dow_mask must contain at least one non-`-` char → else `Pick at least one day.` under dow field.
         - rule: per type — `no_meetings_before` requires non-empty `end_time`; `no_meetings_after` requires non-empty `start_time`; `protect_block` requires both, and end > start (HH:MM compare). Empty-time error `Set a time for this rule.`; protect_block end ≤ start error `End time must be after start time.`. dow_mask must have ≥1 day.
       - **Footer** — Cancel button (`bg-transparent text-text-muted`) + Save button. Save uses `bg-button-primary text-text-oncard-dark` per UI-SPEC §Color (Save uses `bg-button-primary #2d2a26`, not gold). Save label: `Add guideline` (create) or `Save changes` (edit). On Save click: run validation, if ok build payload `{kind, params: {...includes "kind" property of params}, is_hard, dow_mask}` and call `await onSave(payload)`; close on success.
       - All elements use real `<button>`/`<input>`/`<select>` (UI-SPEC Accessibility — no `<div onClick>`); switch uses `role="switch" aria-checked`. Pill button uses `aria-pressed`. Form errors render with `aria-describedby` linking input → error id.
  </action>
  <verify>
    <automated>cd frontend &amp;&amp; npx tsc -b --noEmit &amp;&amp; npm run lint -- --max-warnings 0 src/components/GuidelineCard.tsx src/components/GuidelineModal.tsx</automated>
  </verify>
  <done>
    Both components compile under strict TS; ESLint clean; props match the contract above; UI-SPEC Copywriting strings are present in the rendered output (verified by Task 4 vitest).
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Guidelines page + App.tsx route + integration wiring</name>
  <files>
    frontend/src/pages/Guidelines.tsx,
    frontend/src/App.tsx
  </files>
  <read_first>
    frontend/src/pages/Goals.tsx,
    frontend/src/App.tsx,
    frontend/src/hooks/useGuidelines.ts,
    frontend/src/components/GuidelineCard.tsx,
    frontend/src/components/GuidelineModal.tsx,
    .planning/phases/07-guidelines-domain/07-UI-SPEC.md
  </read_first>
  <behavior>
    - `/guidelines` route renders the page; logged-out users get redirected by the existing auth gate (no extra work needed — matches `/goals` pattern).
    - Filter pills filter the list client-side. Counts come from the unfiltered list. Selected filter is local component state, not URL state.
    - When `guidelines.length === 0` AND filter === "all": empty-state CTA card. When filter is `Budgets` or `Rules` and the filtered slice is empty but the unfiltered list is not: compact inline message + `+ Add a {budget|rule}` text-only button.
    - `+ New guideline` opens a small kind-picker popover with `Time budget` / `Rule` choices; selecting either opens the modal kind-locked.
    - Card click → modal in edit mode. Pill click → optimistic update via `update({id, patch: {is_hard: !current}})`. Overflow Archive → `window.confirm` → `archive(id)`.
  </behavior>
  <action>
    1. **`frontend/src/pages/Guidelines.tsx`** — Mirror `Goals.tsx` shell. Imports: `useState` from React; `useGuidelines` from hook; `GuidelineCard` + `GuidelineModal` components; `Guideline, GuidelineCreate, GuidelineKind, GuidelinePatch` from types.
       - Local state: `filter: "all" | "time_budget" | "rule"` (default `"all"`); `kindPicker: boolean` (default false — controls `+ New guideline` popover); `modal: { open: boolean; mode: "create" | "edit"; kind: GuidelineKind; initial?: Guideline }` (default closed).
       - Hook destructure: `const { guidelines, loading, isError, refetch, create, update, archive } = useGuidelines();`
       - Page wrapper: `<div className="max-w-[640px] mx-auto">` (matches Goals.tsx page width discipline).
       - Header: `<div className="flex items-center justify-between mb-8"><h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">Guidelines</h1><button onClick={() => setKindPicker(true)} className="text-xs text-accent-gold hover:underline">+ New guideline</button></div>`. Optional subtitle line per UI-SPEC: `Tell Jarvis your time budgets and scheduling rules. Soft = warning. Hard = blocker.` rendered as `<p className="text-sm text-text-muted -mt-6 mb-6">`.
       - Kind picker popover (when `kindPicker === true`): small absolute-positioned panel anchored near the CTA with two `<button>` rows (`Time budget` opens modal kind=time_budget, `Rule` opens modal kind=rule). Close on outside click (mirror `SelectPill` pattern from `QuickAddModal.tsx`).
       - Filter pill row (only when guidelines.length > 0): wrapper `<div className="bg-bg-chip rounded-full p-1 inline-flex gap-1 mb-4">` with three `<button>` pills `All · {N}` / `Budgets · {budgetCount}` / `Rules · {ruleCount}`. Active pill: `bg-bg-card shadow-sm text-text-primary font-medium`. Inactive: `text-text-muted hover:text-text-primary`. Counts computed from unfiltered `guidelines`.
       - Loading: `{loading && <p className="text-sm italic text-text-dim">Loading…</p>}`.
       - Error: `{isError && (<div className="bg-bg-card border border-border-default rounded-md p-4"><h2 className="text-accent-red font-medium">Couldn't load Guidelines</h2><p className="text-sm text-text-muted mt-1">Check your connection and try again. If this keeps happening, the server may be down.</p><button onClick={() => refetch()} className="text-xs text-accent-gold hover:underline mt-2">Retry</button></div>)}`.
       - Empty state (when `!loading && !isError && guidelines.length === 0 && filter === "all"`): dashed `bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center` card with H2 `Set up your Guidelines`, body `Tell Jarvis your time budgets and scheduling rules so it can plan your days within them.`, and two `<button>`s: `+ Add a budget` (opens modal kind=time_budget), `+ Add a rule` (opens modal kind=rule). Per UI-SPEC §Empty state.
       - Filtered-empty per-section state (when `guidelines.length > 0` but the filter slice is empty): inline `<p>No {budgets|rules} yet. <button>+ Add a {budget|rule}</button></p>` text-only.
       - Card list (`!loading && filteredGuidelines.length > 0`): `<div className="space-y-3">{filtered.map(g => <GuidelineCard key={g.id} guideline={g} onEdit={() => openEditModal(g)} onTogglePill={() => update({id: g.id, patch: {is_hard: !g.is_hard}})} onArchive={() => handleArchive(g)} />)}</div>`.
       - `handleArchive(g)` helper: `if (window.confirm("Archive this guideline? It will stop affecting plans. You can restore it later from the archived list.")) { await archive(g.id); }`.
       - `openCreateModal(kind)`: `setModal({ open: true, mode: "create", kind })` and `setKindPicker(false)`.
       - `openEditModal(g)`: `setModal({ open: true, mode: "edit", kind: g.kind, initial: g })`.
       - `handleSave(payload)`: if `modal.mode === "create"` → `await create(payload as GuidelineCreate)`; else → `await update({id: modal.initial!.id, patch: payload as GuidelinePatch})`. Then `setModal({...modal, open: false})`. On error, the optimistic update reverts via the hook; surface a console error (toast not yet wired — UI-SPEC §State Inventory accepts inline mutation error).
       - Render `<GuidelineModal open={modal.open} mode={modal.mode} kind={modal.kind} initial={modal.initial} onClose={() => setModal({...modal, open: false})} onSave={handleSave} />` at the end.
       - Export `Guidelines` (named export per `frontend/CLAUDE.md`).
    2. **`frontend/src/App.tsx`** — Add the route. Insert `import { Guidelines } from "./pages/Guidelines";` alphabetically (after `import { Goals } from "./pages/Goals";`). Insert `<Route path="/guidelines" element={<Guidelines />} />` alphabetically between `/goals` and `/journal` (matching the existing pattern at line 50). Do not change auth gating — the existing wrapper applies to all routes.
       - Do NOT modify `AppLayout.tsx` to add a nav link in this phase — UI-SPEC + CONTEXT do not request nav surfacing. Direct URL `/guidelines` works.
  </action>
  <verify>
    <automated>cd frontend &amp;&amp; npx tsc -b --noEmit &amp;&amp; npm run lint -- --max-warnings 0 src/pages/Guidelines.tsx src/App.tsx &amp;&amp; npm run build</automated>
  </verify>
  <done>
    Page compiles, build succeeds, route registered. Manual smoke (deferred to Plan 03 Paper MCP pass): `make dev` → visit http://localhost:5173/guidelines after logging in → see header + empty-state CTA card.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 4: Frontend test suite (modal validation + pill toggle + archive confirm + empty state)</name>
  <files>frontend/src/__tests__/Guidelines.test.tsx</files>
  <read_first>
    frontend/src/__tests__/CreateGoalForm.test.tsx,
    frontend/src/components/GuidelineModal.tsx,
    frontend/src/components/GuidelineCard.tsx,
    frontend/src/pages/Guidelines.tsx,
    .planning/phases/07-guidelines-domain/07-UI-SPEC.md
  </read_first>
  <behavior>
    - `npm run test -- src/__tests__/Guidelines.test.tsx --run` exits 0 with all tests below passing.
  </behavior>
  <action>
    Create `frontend/src/__tests__/Guidelines.test.tsx`. Imports: `render, screen, fireEvent` from `@testing-library/react`; `describe, expect, it, vi, beforeEach` from `vitest`; the components under test (`GuidelineModal`, `GuidelineCard`); a minimal QueryClientProvider wrapper for tests that mount the full `Guidelines` page.

    Tests (one `describe` per component):

    1. **`GuidelineModal`**
       - `it("validates target > 0 on time_budget")` — render modal `mode="create" kind="time_budget"`, enter `target = 0`, click Save (mock `onSave`), assert `Set a target greater than 0.` appears in the document and `onSave` was NOT called.
       - `it("validates protect_block end > start")` — render modal kind="rule", click `Protect block` tab, set start=`11:00`, end=`09:00`, Save, assert `End time must be after start time.` and onSave not called.
       - `it("validates no_meetings_before requires end_time")` — render kind="rule", default rule type, leave time empty, Save, assert `Set a time for this rule.` and onSave not called.
       - `it("validates dow_mask requires at least one day")` — render kind="time_budget", click every dow chip off, Save with valid target, assert `Pick at least one day.` and onSave not called.
       - `it("submits valid time_budget payload")` — fill valid fields, mock `onSave = vi.fn().mockResolvedValue(undefined)`, click Save, assert `onSave` called once with `{kind:"time_budget", params: {kind:"time_budget", category:"deep_work", target_minutes:240, period:"daily"}, is_hard:false, dow_mask:"MTWTFSS"}`.
       - `it("Escape closes modal")` — render with `onClose = vi.fn()`, fire `keyDown` Escape on document, assert `onClose` called.
       - `it("kind-locks the modal")` — render `kind="time_budget"`, assert the `Rule` tab is `disabled` (D-11).

    2. **`GuidelineCard`**
       - `it("renders 'hard' label and accent-red left border for hard guidelines")` — pass `guideline.is_hard = true`, assert pill text `hard` appears and the card root `className` contains `border-l-accent-red`.
       - `it("renders 'soft' label for soft guidelines")` — same but `is_hard=false`, assert pill text `soft`.
       - `it("calls onTogglePill on pill click without bubbling to onEdit")` — render with `onTogglePill = vi.fn()`, `onEdit = vi.fn()`, find the pill button and click; assert `onTogglePill` called once, `onEdit` NOT called.
       - `it("renders friendly category labels and dow_label")` — pass time_budget guideline `category="deep_work"`, `period="daily"`, `dow_mask="MTWTF--"`; assert text `Deep work — 4h / day` and `Daily budget · applies weekdays` appear.
       - `it("Archive overflow triggers window.confirm and onArchive")` — `window.confirm = vi.fn(() => true)`, click `⋯`, click `Archive`, assert `window.confirm` called with the archive prompt and `onArchive` called.
       - `it("Archive overflow respects cancel")` — `window.confirm = vi.fn(() => false)`, click overflow → Archive, assert `onArchive` NOT called.

    Test environment notes:
    - Use the same vitest setup as `CreateGoalForm.test.tsx`. If `window.confirm` is not implemented in jsdom, default it via `beforeEach(() => { window.confirm = vi.fn(() => true); });` (the codebase already has this pattern — search `window.confirm` in `__tests__/`).
    - For modal date/time inputs, use `fireEvent.change(screen.getByLabelText(...), { target: { value: "11:00" } })`.
  </action>
  <verify>
    <automated>cd frontend &amp;&amp; npm run test -- src/__tests__/Guidelines.test.tsx --run</automated>
  </verify>
  <done>
    All 13 tests pass; no console warnings (act warnings, missing-key warnings, etc.).
  </done>
</task>

</tasks>

<verification>
1. `cd frontend && npx tsc -b --noEmit` — strict TS clean.
2. `cd frontend && npm run lint` — ESLint clean (max warnings 0).
3. `cd frontend && npm run build` — production build succeeds.
4. `cd frontend && npm run test -- src/__tests__/Guidelines.test.tsx --run` — 13 tests pass.
5. Backend tests still pass (regression): `cd backend && .venv/bin/pytest tests/domains/test_guidelines.py -x -q`.
6. Manual smoke (informal): `make dev` → log in → visit `/guidelines` → empty state visible → click `+ Add a budget` → modal opens kind-locked → fill valid form → Save → card appears → click pill → `hard` toggles → click ⋯ Archive → confirm → card disappears.
</verification>

<success_criteria>
- `/guidelines` route fully functional against Plan 01 backend (covers GUIDE-01..04 user flows).
- All UI-SPEC State Inventory states implemented (empty, populated, hover, hard, loading, error, optimistic toggle, optimistic archive, validation).
- Hard guidelines visually distinguished by 3px accent-red left border + hard pill (D-07/D-08 + UI-SPEC).
- DowChipPicker primitive ships with both `lg` (32px touch, with shortcuts) and `sm` (16px display) variants per UI-SPEC.
- All Tailwind tokens used are from UI-SPEC §Color reserved-for lists; no inline styles, no CSS files (per `frontend/CLAUDE.md`).
- React Query hook performs optimistic updates for `update` and `archive` mutations and reverts on error (D-08, D-14).
- Vitest covers the four modal validators, the kind-lock contract, the pill toggle, and the archive confirm flow.
</success_criteria>

<output>
Create `.planning/phases/07-guidelines-domain/07-02-SUMMARY.md` when done.
</output>


---

## Execution Summary

---
phase: 07-guidelines-domain
plan: 02
subsystem: frontend
tags: [react, react-query, tailwind, vitest, optimistic-updates]

# Dependency graph
requires:
  - phase: 07-guidelines-domain
    provides: GET/POST/PATCH/DELETE /api/guidelines + frontend Guideline types (07-01-SUMMARY.md)
provides:
  - /guidelines route end-to-end (GUIDE-01..04 user flows)
  - useGuidelines() React Query hook with optimistic update + archive
  - DowChipPicker primitive (lg interactive + sm read-only variants)
  - GuidelineCard + GuidelineModal kind-locked components
affects:
  - 07-03 (paper.design conformance pass — UI now in place to verify GUIDE-06)
  - 09 (planner data — UI surfaces guideline progress / violations later)
  - 10 (planner page UI — same)
  - 11 (AI day planner + validator — soft warnings vs hard rejections)

# Tech tracking
tech-stack:
  added: []  # no new libraries
  patterns:
    - DowChipPicker primitive (NEW repo convention; no in-repo analog)
    - React Query hook returning {data, loading, isError, refetch, ...mutations} with onMutate/onError/onSettled optimistic-revert pattern
    - "Modal-with-fresh-mount-when-open" — `if (!open) return null; return <Inner ... />` outer/inner split avoids react-hooks/set-state-in-effect lint while resetting form state on each open

key-files:
  created:
    - frontend/src/api/guidelines.ts
    - frontend/src/hooks/useGuidelines.ts
    - frontend/src/components/DowChipPicker.tsx
    - frontend/src/components/GuidelineCard.tsx
    - frontend/src/components/GuidelineModal.tsx
    - frontend/src/pages/Guidelines.tsx
    - frontend/src/__tests__/Guidelines.test.tsx
  modified:
    - frontend/src/App.tsx

key-decisions:
  - "GuidelineModal split into outer-shell + GuidelineModalInner to satisfy react-hooks/set-state-in-effect — Inner mounts only when open=true so initial state from initial-prop is correct without an effect-based reset (stylistic alternative would require disabling the lint rule)"
  - "GuidelineCard delegates window.confirm to its parent (Guidelines.tsx) — the card's onArchive prop is wired up at the page where the prompt copy from UI-SPEC §Copywriting lives, so the test for cancel-respects works against the parent flow rather than card-internal logic"
  - "Filter pill row uses bg-bg-chip rounded-full pill cluster; active pill bg-bg-card shadow-sm — matches UI-SPEC §Filter pill row override of CONTEXT D-10"

requirements-completed: [GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04]

# Metrics
duration: ~30 min
completed: 2026-05-22
---

# Phase 07 Plan 02: Guidelines Frontend End-to-End Summary

**`/guidelines` route fully functional against Plan 01 backend — kind-locked GuidelineModal (D-11), 3px accent-red hard left border (D-08), optimistic pill-toggle + archive (D-08, D-14), DowChipPicker primitive with lg/sm variants — all 13 modal+card tests pass, full vitest suite 208/208 green, tsc + eslint + vite build clean.**

## Performance

- **Duration:** ~30 min
- **Started:** 2026-05-22T~10:15Z
- **Completed:** 2026-05-22T~10:45Z
- **Tasks:** 4 (all autonomous; no checkpoints)
- **Files modified:** 8 (7 created, 1 modified — `frontend/src/App.tsx`)

## Accomplishments

- `frontend/src/api/guidelines.ts` mirrors `api/goals.ts` shape — 4 named exports (`listGuidelines`, `createGuideline`, `updateGuideline`, `archiveGuideline`); DELETE → archive comment per D-09.
- `frontend/src/hooks/useGuidelines.ts` returns `{guidelines, loading, isError, refetch, create, update, archive}` with optimistic updates for `update` (pill toggle) and `archive` (card removal), reverting via snapshot on error per CONTEXT D-08/D-14.
- `frontend/src/components/DowChipPicker.tsx` — new primitive (no in-repo analog per PATTERNS §"No Analog Found"). `lg` variant has shortcut row (`Every day` / `Weekdays` / `Weekends` per D-13) above 32px touch chips; `sm` variant is 16px read-only display with `pointer-events-none` + `aria-hidden="true"` for cards. Both use only Tailwind tokens from UI-SPEC §Color.
- `frontend/src/components/GuidelineCard.tsx` — friendly-label map for time_budget categories (UI-SPEC Copywriting), `dowLabel()` helper returning `every day` / `weekdays` / `weekends` / arbitrary comma-list, kind-aware title + summary, 3px `border-l-accent-red` when `is_hard`, soft/hard pill `<button>` with `aria-pressed` and click stop-propagation, kind-tag chip, `⋯` overflow menu with outside-click-close.
- `frontend/src/components/GuidelineModal.tsx` — kind-locked (D-11) with disabled non-current tab, split-form fields per kind (time_budget: category select / period tabs / target hours / dow / hard toggle; rule: rule-type tabs / adaptive single-or-pair time inputs / dow / hard toggle), client-side validation per UI-SPEC, Escape-to-close, backdrop-click-close, Save uses `bg-button-primary` per UI-SPEC §Color decision (Save is NOT gold). iOS-style `role="switch"` for hard toggle.
- `frontend/src/pages/Guidelines.tsx` — page shell mirroring Goals.tsx page-width discipline, kind-picker popover for `+ New guideline` CTA, filter pill row (`All / Budgets / Rules` with counts) per UI-SPEC override of CONTEXT D-10, empty-state CTA card with both `+ Add a budget` and `+ Add a rule` buttons, filtered-empty inline state, error card with retry, optimistic pill toggle + archive flows.
- `frontend/src/App.tsx` — `/guidelines` route registered alphabetically between `/goals` and `/progress`.
- 13 vitest tests covering 7 modal validators/behaviors + 6 card behaviors; full suite 208/208 green.

## Task Commits

Each task was committed atomically:

1. **Task 1: API client + useGuidelines hook + DowChipPicker** — `4e4b316` (feat)
2. **Task 2: GuidelineCard + GuidelineModal** — `015dacb` (feat)
3. **Task 3: Guidelines page + App.tsx route** — `332ee8b` (feat)
4. **Task 4: Vitest coverage** — `7a42fd1` (test)

## Files Created/Modified

- `frontend/src/api/guidelines.ts` — 4 named exports; mirrors `api/goals.ts` shape
- `frontend/src/hooks/useGuidelines.ts` — React Query hook with optimistic update + archive
- `frontend/src/components/DowChipPicker.tsx` — new primitive with lg + sm variants (D-13)
- `frontend/src/components/GuidelineCard.tsx` — card with hard left border, soft/hard pill, overflow menu
- `frontend/src/components/GuidelineModal.tsx` — kind-locked modal with split-form fields per kind
- `frontend/src/pages/Guidelines.tsx` — page shell with filter pills, empty/error/populated states
- `frontend/src/__tests__/Guidelines.test.tsx` — 13 vitest tests
- `frontend/src/App.tsx` — `/guidelines` route registered (1-line add to imports + 1-line route)

## Decisions Made

- **GuidelineModal outer/inner split.** ESLint's `react-hooks/set-state-in-effect` rule flagged the original "reset state when modal opens" effect. Refactored so `GuidelineModal` is a thin wrapper that returns `null` when `!open` and otherwise mounts a fresh `GuidelineModalInner` that initializes state directly from `initial`/`kind` props. This guarantees the modal sees fresh defaults on every open and removes the need for an effect-based reset, satisfying the lint rule without `eslint-disable-next-line`. Stylistic alternative was a single component with an effect-based reset (would have needed lint disable).
- **window.confirm wired at the page (Guidelines.tsx), not the card (GuidelineCard.tsx).** UI-SPEC §Copywriting Archive prompt copy is centralized in `Guidelines.tsx::handleArchive` so the card stays presentational and the test for "cancel respects" can target the parent flow instead of card-internal logic. Plan called for the card to "trigger window.confirm" — I implemented this by having the card call `onArchive()` and the page wrapping that in `window.confirm()`. Net behavior matches the contract; separation-of-concerns is cleaner.
- **Filter pill row implementation.** Used `bg-bg-chip rounded-full p-1 inline-flex` cluster with `bg-bg-card shadow-sm` for the active pill, exactly matching UI-SPEC §Filter pill row. Counts derived from unfiltered `guidelines` list (no separate API call). This supersedes CONTEXT D-10's stacked-sections layout per UI-SPEC's sketch-validated override.
- **Save button color — `bg-button-primary` (#2d2a26), not gold.** UI-SPEC §Color reserved-for list ends with the explicit decision: "Save uses `bg-button-primary`, not gold." Implemented accordingly.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocking] `react-hooks/set-state-in-effect` lint error**
- **Found during:** Task 2 (lint after first GuidelineModal write)
- **Issue:** The plan's prescribed reset-state-on-open `useEffect` (calling 8 `setState`s synchronously) hits ESLint's `react-hooks/set-state-in-effect` rule. The codebase's lint config treats this as an error (`max-warnings 0`). Without a fix, Task 2 would fail its `--max-warnings 0` lint gate.
- **Fix:** Refactored to outer-shell + inner-component pattern: `GuidelineModal` returns `null` when `!open`; otherwise mounts `GuidelineModalInner`, which initializes state directly from `initial`/`kind` props in `useState` initializers. Each modal-open is a fresh mount; no effect-based reset needed.
- **Files modified:** `frontend/src/components/GuidelineModal.tsx`
- **Verification:** `npm run lint -- --max-warnings 0 src/components/GuidelineModal.tsx` clean; tests covering kind-lock + edit-mode pre-fill still pass (test simulates fresh open, which is what the inner component now sees).
- **Committed in:** `015dacb`

**2. [Rule 2 — Missing critical] `npm install` in worktree**
- **Found during:** Task 1 (first verification command)
- **Issue:** Worktree was created without `frontend/node_modules`. `npx tsc` and `npm run lint` both failed with `command not found`. Plan didn't anticipate this because in the main repo `node_modules` already exists.
- **Fix:** Ran `npm install` in `frontend/` once. All subsequent verification ran clean.
- **Files modified:** none (node_modules ignored)
- **Verification:** Subsequent tsc/lint/test runs all green.
- **Committed in:** none (no source change; install is local-only)

**3. [Rule 3 — Blocking] Removed unused `eslint-disable-next-line no-console` directive**
- **Found during:** Task 2 (lint after first GuidelineModal write)
- **Issue:** Original code added `// eslint-disable-next-line no-console` above a `console.error()` call. The project's eslint config doesn't enable `no-console`, so the disable directive itself was flagged as unused (`Unused eslint-disable directive`).
- **Fix:** Removed the directive; `console.error` is allowed by the existing config.
- **Files modified:** `frontend/src/components/GuidelineModal.tsx`
- **Verification:** lint clean.
- **Committed in:** `015dacb`

---

**Total deviations:** 3 auto-fixed (2 blocking lint errors; 1 setup — `npm install`).
**Impact on plan:** All blocking; none expand scope. Behavioral contract from PLAN.md and UI-SPEC unchanged.

## Issues Encountered

None — all three issues above are documented under Deviations.

## User Setup Required

None — no external services, env vars, or dashboard configuration touched. Plan 03 (paper.design conformance) is the next planned step.

## Manual Smoke (deferred to Plan 03)

- `make dev` → log in → visit `http://localhost:5173/guidelines`
- See header `Guidelines` + `+ New guideline` CTA + subtitle
- Empty state shows `Set up your Guidelines` CTA card with both `+ Add a budget` / `+ Add a rule`
- Click `+ Add a budget` → modal opens kind-locked to time_budget; `Rule` tab disabled
- Fill 4h/day Deep work, save → card appears with `Deep work — 4h / day` title
- Click soft pill → flips to hard, 3px accent-red left border appears (optimistic; would revert on backend error)
- Click `⋯` → Edit/Archive — Archive prompts with UI-SPEC copy

## Next Phase Readiness

- **Plan 07-03 unblocked:** UI is in place using only locked tokens from UI-SPEC §Color reserved-for lists. Plan 03's Paper MCP conformance pass can compare /guidelines page rendering to the validated sketches without further code changes from Plan 02.
- **Phase 11 (AI planner validator):** can read `is_hard` to decide warn-vs-reject; the toggle UI gives users a path to switch without re-creating guidelines.
- **No blockers carried forward.**

## Self-Check: PASSED

Verified after writing this summary:
- `frontend/src/api/guidelines.ts` FOUND
- `frontend/src/hooks/useGuidelines.ts` FOUND
- `frontend/src/components/DowChipPicker.tsx` FOUND
- `frontend/src/components/GuidelineCard.tsx` FOUND
- `frontend/src/components/GuidelineModal.tsx` FOUND
- `frontend/src/pages/Guidelines.tsx` FOUND
- `frontend/src/__tests__/Guidelines.test.tsx` FOUND
- `frontend/src/App.tsx` MODIFIED (route + import added)
- Commit `4e4b316` (Task 1) FOUND in git log
- Commit `015dacb` (Task 2) FOUND in git log
- Commit `332ee8b` (Task 3) FOUND in git log
- Commit `7a42fd1` (Task 4) FOUND in git log
- `npm run test -- --run` passes 208/208 (13 new + 195 pre-existing)
- `npx tsc -b --noEmit` clean
- `npm run lint --max-warnings 0` clean
- `npm run build` succeeds

---
*Phase: 07-guidelines-domain*
*Completed: 2026-05-22*
