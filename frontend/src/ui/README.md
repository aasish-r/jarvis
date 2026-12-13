# `src/ui` — design system primitives

The only place UI styling lives. Build every new component, button, input, chip,
and overlay from these. Tokens are defined in [`../index.css`](../index.css)
(`@theme`) and match [`docs/design-system.md`](../../../docs/design-system.md).

See the live reference at `/design-system` (dev only).

## Rules

1. **Import from `../ui`**, not Tailwind class strings, for anything a primitive
   covers: `Button`, `Card`, `Input`/`Textarea`/`Select`/`InlineInput`, `Chip`,
   `Text`, `Heading`, `SectionLabel`, `Modal`, `Drawer`, `Popover`/`MenuItem`,
   `Banner`, `EmptyState`, `LoadingText`, `ProgressBar`, `Spinner`, `Divider`, `Markdown` (safe subset for Assistant replies: bold, italic, code, lists, headings as bold lines; HTML stays text),
   `IconButton`, `ExternalLink` (new-tab link), `ShellIconButton` / `SHELL_ICON_CLASS` (44px top-bar and rail controls) and the `HomeIcon` / `MenuIcon` / `ChevronLeftIcon` / `ChevronRightIcon` set.
2. **Reach for a primitive, not the raw element.** No intrinsic `<button>`,
   `<input>`, `<select>`, `<textarea>` or `<a>`; use `Button`, `IconButton`, `ExternalLink`,
   `Input`, `Textarea`, `Select`, `InlineInput`. No native `alert`/`confirm`
   either — `useConfirm()` returns a promise-backed dialog and `useToast()`
   reports non-blocking errors.
3. **Never** use Tailwind's default palette (`bg-gray-100`, `text-blue-700`),
   raw hex or `rgba()` in `className`, arbitrary type sizes (`text-[11px]`,
   `tracking-[0.1em]`), or off-system radius/shadow (`rounded-2xl`, `shadow-lg`).
   `npm run lint` rejects these via `design-system/no-off-system-utilities`.
4. **Pick a semantic type variant**, never a raw size: `Text variant="prose" |
"body" | "label" | "micro"`, `Heading variant="display" | "hero" | "section" |
"rail"`. Future copy therefore looks like existing copy. To recolour one,
   pass `tone="primary" | "secondary" | "muted" | "dim" | "danger" | "gold"`
   — it replaces the variant's colour; a `className` colour would not.
5. **Use a variant prop, not a className override.** There is no tailwind-merge;
   conflicting utilities resolve by stylesheet order, not class order. If you
   need a variant the primitive lacks, add it to the primitive.
6. **Warm only.** No blues, purples, cool grays, or green success. Absences are
   quiet (`EmptyState`), never amber or red.
7. `style={{…}}` is allowed only for data-driven values (e.g. Google Calendar
   colors, computed widths) — not for static styling.

## Breakpoints

`useMediaQuery` / `useIsMobileLayout` / `useIsWideLayout` and the `MOBILE_QUERY`
/ `WIDE_QUERY` literals live in this folder ([`useMediaQuery.ts`](useMediaQuery.ts)),
beside `useToast` and `useConfirm`. A primitive must not import from `hooks/` —
the design system owns its own breakpoints.

## Tokens

Colors: `bg-page`, `bg-rail`, `bg-card`, `bg-chip`, `bg-edit`, `bg-button-primary`,
`border-default`, `border-subtle`, `border-focus`, `text-primary/secondary/muted/
dim/disabled`, `accent-gold[-soft|-pale|-dark]`, `accent-red[-dark]`, `danger-bg`,
`scrim`, `life-work-*`, `life-personal-*`, `note-cream`, `note-sand`,
`note-butter`, `note-clay`, `note-sage` (warm board-card tints; `cream`,
`butter`, `clay` and `sage` are the four override swatches, `null` is the
automatic zone tint, and no other colour is storable).

Type: `text-micro` (9), `text-tiny` (10), `text-label` (11), `text-xs` (12),
`text-body-sm` (13), `text-sm` (14), `text-prose` (15), `text-lg`, `text-hero`
(22), `text-display` (32); tracking: `tracking-label`, `tracking-display`,
`tracking-heading`, `tracking-tight`.

## Adding a primitive

Base its API on repeated real usage, not speculation. Add a test in
`src/__tests__/`. Off-system styling in `src/ui` fails lint immediately.

## Enforcement

`design-system/no-off-system-utilities` runs as an error across all of
`frontend/src` (see `frontend/eslint.config.js`). There is no allowlist — the
whole frontend is migrated. Adding a banned utility fails `npm run lint`.

`design-system/no-raw-interactive` (raw `<button>`/`<input>`/`<select>`/
`<textarea>`/`<a>` and native `alert`/`confirm`) is the interactive-element seam.
It is **not** app-wide yet: the legacy tree is full of raw elements, so it runs
as an error only on the files listed in `eslint.config.js` that have been
migrated. `AssistantConversation` and `TaskDetailModal` are the first. Add a
file to that list as you migrate it; there is no silent pass — a file in the
list must be primitive-only.
