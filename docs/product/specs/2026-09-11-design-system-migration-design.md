# Design System Migration

> Date: 2026-09-11
> Status: Proposed (awaiting go-ahead)
> Companion mockup: [`docs/product/mockups/2026-09-11-design-system-mockup.html`](../mockups/2026-09-11-design-system-mockup.html)
> Visual source of truth: [`2026-04-29-ui-design-system.md`](2026-04-29-ui-design-system.md)

## 1. Purpose

The Jarvis design tokens already exist (`frontend/src/index.css`, Tailwind v4 `@theme`) and match the locked design spec. What does **not** exist is a way to *use* them consistently or *stop* drift. Today every component hand-rolls Tailwind class strings. The result:

- The primary-button string is duplicated **33× across 27 files** in at least 7 shapes.
- Four competing button color conventions (`bg-bg-button-primary`, legacy `bg-text-primary text-bg-page`, gold `bg-accent-gold text-white`, destructive `bg-red-600`).
- **425 arbitrary `text-[Npx]`** usages across **104 files**.
- **17 files** use default Tailwind palettes (`gray-`, `blue-`, `amber-`, `purple-`, `emerald-`, `slate-`, `sky-`, `violet-`, `rose-`).
- **12 files** use raw hex (`#22c55e`, `#fffdf9`, `#fdf0ec`, `#5e7056`, …).
- **8 usages** of the undefined token `accent-gold-dark` (gold buttons have no hover), plus `bg-surface-strong`, `bg-accent-blue`, `text-accent-yellow`.
- **9 hand-rolled modals** and **14+ popovers** that disagree on `role="dialog"`, Escape, focus trap, scroll lock, backdrop opacity (`/20`–`/80`), radius, and padding.
- **3 independent toast surfaces** that can stack, violating spec §7.3.

This feature builds the missing middle layer — **primitives that read tokens, plus lint that forbids going around them** — and migrates the existing UI onto it.

## 2. Product intent

A future contributor (human or agent) adding a component, a line of text, or a new page should reach for `frontend/src/ui` and get Jarvis styling by default. If they instead reach for `bg-gray-500`, `text-[11px]`, or `#22c55e`, `npm run lint` fails.

### Goals

1. A small, deep primitive layer in `frontend/src/ui` covering the real repeated shapes.
2. Token gaps closed (missing hover/scrim/semantic colors; the small type scale actually in use).
3. A live `/design-system` route (dev-only) rendering every primitive in all states — the living source of truth, doubling as the mockup.
4. Local ESLint rules that ban off-system colors, raw hex, arbitrary type sizes, and off-system radius/shadow.
5. All existing screens migrated onto primitives; the lint allowlist shrinks to empty and is deleted.
6. One modal, one menu/popover, and one notice API replacing the bespoke implementations.
7. A usage doc (`frontend/src/ui/README.md`) and an `AGENTS.md` rule so agents follow the system automatically.

### Non-goals

- No visual redesign. The migration must preserve the current warm look; primitives encode what is already there. Any intentional visual change (e.g. removing stray `rounded-2xl`) is called out in the plan.
- No new runtime dependencies. `cn` is a 3-line helper, not `clsx`/`tailwind-merge`.
- No Storybook or component-explorer tooling.
- No API, data-model, or backend changes.
- Chrome extension popup remains exempt (lives in browser chrome).

## 3. Design

### 3.1 Token additions (`frontend/src/index.css` `@theme`)

Add missing **semantic colors**. Do not add decorative colors.

| Token | Value | Replaces |
|---|---|---|
| `--color-accent-gold-dark` | `#b3874f` | undefined `accent-gold-dark` (8 uses) |
| `--color-danger-bg` | `#fdf0ec` | `#fdf0ec` (TaskCard priority chips) |
| `--color-scrim` | `rgba(45,42,38,0.35)` | `bg-black/20`, `/30`, `/35` modal backdrops |
| `--color-life-work-bg` / `-border` / `-text` | `#ece0cc` / `#ece0cc` / `#c89b63` | `lifeArea.ts` work chip |
| `--color-life-personal-bg` / `-border` / `-text` | `#eef3ea` / `#d9e3d2` / `#5e7056` | `lifeArea.ts` personal chip + `#5e7056` |

Add the **small type scale** the codebase actually uses. These render as `text-micro`, `text-tiny`, `text-label`, `text-body-sm`, `text-prose`, `text-hero`, plus a `tracking-label` utility.

| Token | Size / line-height | Replaces |
|---|---|---|
| `--text-micro` | `9px` / `1.3` | `text-[9px]` (66) |
| `--text-tiny` | `10px` / `1.4` | `text-[10px]` (100) |
| `--text-label` | `11px` / `1.5` | `text-[11px]` (171) |
| `--text-body-sm` | `13px` / `1.5` | `text-[12px]`/`text-[13px]` (48) |
| `--text-prose` | `15px` / `1.7` | `text-[15px]` reflection prose (7) |
| `--text-hero` | `22px` / `1.2` | `text-[22px]` page heroes (17) |
| `--tracking-label` | `0.1em` | `tracking-[0.1em]` and friends |

`text-xs` (12) and `text-sm` (14) keep Tailwind's defaults. Sizes `18/20/24/28/32` use `text-lg/xl/2xl/3xl` / `text-[32px]` only through `Heading` variants.

Resolve the three undefined utilities during migration: `bg-surface-strong` → `bg-bg-chip`, `bg-accent-blue/30` → the relevant life-area token, `text-accent-yellow` → `accent-gold`.

### 3.2 Primitives (`frontend/src/ui/`)

A deep module: small public surface, no knowledge of domain. Public API via `src/ui/index.ts`.

| Primitive | API (summary) |
|---|---|
| `Button` | `variant="primary" \| "gold" \| "ghost" \| "danger" \| "text"`, `size="sm" \| "md" \| "lg"`, `loading`, `fullWidth`, all `<button>` attrs |
| `IconButton` | `label` (required,→`aria-label`), `variant`, `size`, `children` icon |
| `Card` | `variant="default" \| "subtle" \| "high" \| "ai"`, `padding="none" \| "sm" \| "md" \| "lg"`, `as` |
| `CardHeader` / `CardTitle` / `CardBody` / `CardFooter` | composition helpers |
| `Label` / `Field` / `Input` / `Textarea` / `Select` / `InlineInput` / `FieldHint` | gold focus, page resting bg, `invalid` state |
| `Chip` | `variant="neutral" \| "gold" \| "danger" \| "outline"`, `size`, `micro`, `shape="pill" \| "rail"` |
| `LifeAreaChip` | domain-aware chip built on `Chip` (absorbs `lib/lifeArea.ts` colors) |
| `Text` | `variant="prose" \| "quote" \| "body" \| "label" \| "micro" \| "muted"`, `as` |
| `Heading` | `variant="display" \| "hero" \| "section" \| "rail"`, `as` |
| `SectionLabel` | `label.micro` caps |
| `Modal` | `open`, `onClose`, `title`, `size="sm" \| "md" \| "lg"`, `footer`, `closeOnBackdrop`, `initialFocusRef`. Portal + scrim token + `role="dialog"` + `aria-modal` + Escape + focus trap/restore + scroll lock |
| `Drawer` | right-anchored panel (absorbs `ViewPanel`) |
| `Popover` / `Menu` / `MenuItem` / `MenuSeparator` | anchor + viewport collision, outside-click, Escape, `role="menu"` |
| `ToastProvider` / `useToast` | **single** notice surface; repeat calls update in place and reset the timer (spec §7.3) |
| `Banner` | `variant="default" \| "inline"`, `tone="info" \| "danger"` |
| `EmptyState` / `LoadingText` | the `—` / `Loading…` family |
| `ProgressBar` | spec §13.6, detail views only |
| `Spinner` | inline pending indicator |
| `Divider` | `border.subtle` / `border.default` variants |

`Text`/`Heading` are the answer to "text added etc will look similar": future copy picks a semantic variant, never a raw size.

### 3.3 Enforcement (local ESLint plugin)

New `frontend/eslint-rules/design-system.js` exporting a plugin with one rule, `design-system/no-off-system-utilities`, applied to `className` attribute values (string, template, and `cn(...)` arguments). Each finding is an error with an actionable message.

Banned patterns:

- Default palettes: `(bg|text|border|ring|fill|stroke|from|to|via|divide|outline|decoration|accent|caret)-(gray|slate|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-<n>`.
- Raw hex / `rgba(...)` inside `className` or bracket color utilities.
- Arbitrary type: `text-[Npx]`, `tracking-[…]`, `leading-[…]`.
- Off-system radius: `rounded-(xl|2xl|3xl|[…])`.
- Off-system shadow: `shadow-(md|lg|xl|2xl|[…])` (`shadow-sm` and `shadow-floating` allowed).

`style={{…}}` is exempt (data-driven colors such as Google Calendar backgrounds are legitimate). Tests via ESLint `RuleTester` in `frontend/src/__tests__/design-system-lint.test.ts`.

**Incremental enforcement.** The rule is `error` immediately for `src/ui/**` and the `/design-system` page. For every not-yet-migrated file it is `off` via an explicit `overrides` allowlist in `eslint.config.js`. Each migration phase deletes its files from the allowlist. Phase 7 deletes the allowlist entirely.

### 3.4 Living style guide

`frontend/src/pages/DesignSystem.tsx`, mounted at `/design-system` only when `import.meta.env.DEV`. Renders tokens and every primitive in all variants/states. Hidden from nav. This is both the reviewer mockup and the artefact future contributors read.

## 4. Migration strategy

Seven phases, one commit each, each independently lint-clean, type-clean, build-clean, and browser-verified. Visual changes are preservative; any deliberate normalization is listed.

1. **Foundation** — tokens, `src/ui` primitives + tests, `/design-system` route, eslint plugin + allowlist, docs. No existing UI touched.
2. **Shell** — `AppShell`, `TopNav`, `VerbDropdown`, `BellDropdown`, `BellCard`, `CompanionRail`, `RailWidget`, `RailEditMode`, all `widgets/*`, `pills/*`, `LifeAreaChip`, `CaloriesChip`.
3. **Simple pages** — `Login`, `Register`, `Today`, `Journal`, `Goals`, `Guidelines`, `Learnings`, `Limitations`, `Settings`.
4. **Tasks/planner** — `Tasks`, `Planner`, `TaskBoard`, `BoardColumn`, `TaskCard`, `TaskDetailModal`, `TimeGrid`, `TimeSlot`, `GridBlock`, `ProposedBlock`, `SlotEditor`, `ManualSlotPopover`, planner headers/overlays.
5. **Health/fitness/mental/charts** — `Fitness`, `WholeHealth`, `HealthAccess`, `HealthVisitBrief`, `MentalHealth`, `Progress`, health components, `*Chart`, `WorkoutHeatmap`, comment thread/composer/bubble.
6. **Overlay consolidation** — replace all 9 modals with `Modal`, menus/popovers with `Popover`/`Menu`, toasts with `useToast`, drawers with `Drawer`; delete bespoke overlay code.
7. **Lock it in** — remove the allowlist, fix any residual, update `AGENTS.md`, final full verification.

### Deliberate normalizations (visual changes)

- `rounded-2xl`/`rounded-xl` health cards → `radius.lg` (8px) or `radius.md`.
- Modal scrims unify to the `scrim` token; all modals use `shadow-floating` (spec §2.5 reserves shadows for floating layers).
- `shadow-sm` on `viewComponents/*` cards is retained (low-risk, subtle); `shadow-md/lg` removed.
- `text-green-600` success messaging → `text-text-muted` (spec forbids green success).
- Gold button hover gains a real `accent-gold-dark`; legacy `bg-text-primary text-bg-page` buttons become `Button variant="primary"` (adds the hover/active states they were missing).

## 5. Validation and error handling

- `Button loading` sets `aria-busy` and disables, preserving the current `Thinking…`/`Saving…` copy.
- `Modal` traps focus and restores it on close; Escape and backdrop close unless `closeOnBackdrop={false}`.
- `Input invalid` sets `aria-invalid` and `border-accent-red`.
- `useToast` never stacks; a second call updates the existing notice and resets the timer.
- Lint failures name the offending class and the token/variant to use instead.

## 6. Acceptance criteria

1. `frontend/src/ui/index.ts` exports the primitives above with tests for Button, Chip, Modal (Escape/focus), and `useToast` (no stacking).
2. `/design-system` renders every primitive in DEV and is not present in a production build.
3. ESLint `no-off-system-utilities` passes on the whole codebase with **no allowlist**.
4. Zero occurrences of default-palette utilities, raw hex in `className`, `text-[Npx]`, or undefined tokens in `frontend/src` (excluding the Chrome extension).
5. All 9 modals, 14+ popovers, and 3 toasts route through `Modal`/`Popover`/`useToast`.
6. `npm run lint`, `npm run typecheck`, and `npm run build` pass in `frontend`.
7. Browser check: `/design-system` plus one migrated route per phase, desktop + mobile, no console/network errors, empty and populated states.
8. `AGENTS.md` documents: use `src/ui` primitives; no raw palette/hex/arbitrary sizes; run `npm run lint`.

## 7. Risks

- **Visual regression across ~140 files.** Mitigated by preservative primitives, one phase per commit, and browser checks per phase.
- **Over-abstraction.** Mitigated by basing the API strictly on the inventory; no primitive without repeated real usage.
- **Enforcement false positives.** Mitigated by scoping the rule to `className`/`cn`, exempting `style`, and by the shrinking allowlist.
- **Scope/session size.** Seven phases is large; Phase 1 alone delivers "future components look right."
