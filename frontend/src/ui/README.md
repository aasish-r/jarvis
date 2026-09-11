# `src/ui` — design system primitives

The only place UI styling lives. Build every new component, button, input, chip,
and overlay from these. Tokens are defined in [`../index.css`](../index.css)
(`@theme`) and match
[`docs/product/specs/2026-04-29-ui-design-system.md`](../../../docs/product/specs/2026-04-29-ui-design-system.md).

See the live reference at `/design-system` (dev only).

## Rules

1. **Import from `../ui`**, not Tailwind class strings, for anything a primitive
   covers: `Button`, `Card`, `Input`/`Textarea`/`Select`, `Chip`, `Text`,
   `Heading`, `SectionLabel`, `Modal`, `Drawer`, `Popover`/`MenuItem`, `Banner`,
   `EmptyState`, `LoadingText`, `ProgressBar`, `Spinner`, `Divider`, `IconButton`.
2. **Never** use Tailwind's default palette (`bg-gray-100`, `text-blue-700`),
   raw hex or `rgba()` in `className`, arbitrary type sizes (`text-[11px]`,
   `tracking-[0.1em]`), or off-system radius/shadow (`rounded-2xl`, `shadow-lg`).
   `npm run lint` rejects these via `design-system/no-off-system-utilities`.
3. **Pick a semantic type variant**, never a raw size: `Text variant="prose" |
   "body" | "label" | "micro"`, `Heading variant="display" | "hero" | "section" |
   "rail"`. Future copy therefore looks like existing copy.
4. **Use a variant prop, not a className override.** There is no tailwind-merge;
   conflicting utilities resolve by stylesheet order, not class order. If you
   need a variant the primitive lacks, add it to the primitive.
5. **Warm only.** No blues, purples, cool grays, or green success. Absences are
   quiet (`EmptyState`), never amber or red.
6. `style={{…}}` is allowed only for data-driven values (e.g. Google Calendar
   colors, computed widths) — not for static styling.

## Tokens

Colors: `bg-page`, `bg-rail`, `bg-card`, `bg-chip`, `bg-edit`, `bg-button-primary`,
`border-default`, `border-subtle`, `border-focus`, `text-primary/secondary/muted/
dim/disabled`, `accent-gold[-soft|-pale|-dark]`, `accent-red[-dark]`, `danger-bg`,
`scrim`, `life-work-*`, `life-personal-*`.

Type: `text-micro` (9), `text-tiny` (10), `text-label` (11), `text-xs` (12),
`text-body-sm` (13), `text-sm` (14), `text-prose` (15), `text-lg`, `text-hero`
(22), `text-display` (32); tracking: `tracking-label`, `tracking-display`,
`tracking-heading`, `tracking-tight`.

## Adding a primitive

Base its API on repeated real usage, not speculation. Add a test in
`src/__tests__/`. Off-system styling in `src/ui` fails lint immediately.

## Migration note

Existing files not yet migrated are listed in `pendingMigration` in
`eslint.config.js`. Each phase of
[`docs/product/plans/2026-09-11-design-system-migration.md`](../../../docs/product/plans/2026-09-11-design-system-migration.md)
removes its files; the list ends empty and is deleted.
