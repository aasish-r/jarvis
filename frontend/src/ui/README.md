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
   `Input`, `Textarea` (`grow` sizes it to its text, capped at 40% of the
   viewport), `Select`, `InlineInput`. No native `alert`/`confirm`
   either — `useConfirm()` returns a promise-backed dialog and `useToast()`
   reports non-blocking errors.
3. **Never** use Tailwind's default palette (`bg-gray-100`, `text-blue-700`),
   raw hex or `rgba()` in `className`, arbitrary type sizes (`text-[11px]`),
   letter-spacing, `uppercase`, or off-system radius/shadow (`rounded-2xl`).
   `npm run lint` rejects these via `design-system/no-off-system-utilities`.
4. **Pick a semantic type variant**, never a raw size: `Text variant="prose" |
"body" | "label" | "micro"`, `Heading variant="display" | "hero" | "section" |
"rail"` (see Type roles below). Future copy therefore looks like existing copy. To recolour one,
   pass `tone="primary" | "secondary" | "muted" | "dim" | "danger" | "gold"`
   — it replaces the variant's colour; a `className` colour would not.
5. **Use a variant prop, not a className override.** There is no tailwind-merge;
   conflicting utilities resolve by stylesheet order, not class order. If you
   need a variant the primitive lacks, add it to the primitive.
6. **Warm only.** No blues, purples, cool grays, or green success. Absences are
   quiet (`EmptyState`), never amber or red. No white cards, no gradients, no
   uppercase, no letter-spacing, no emoji.
7. `style={{…}}` is allowed only for data-driven values (e.g. Google Calendar
   colors, computed widths) — not for static styling.

## Breakpoints

`useMediaQuery` / `useIsMobileLayout` / `useIsWideLayout` and the `MOBILE_QUERY`
/ `WIDE_QUERY` literals live in this folder ([`useMediaQuery.ts`](useMediaQuery.ts)),
beside `useToast` and `useConfirm`. A primitive must not import from `hooks/` —
the design system owns its own breakpoints.

## Tokens (look A, "Warm paper, sharper")

Defined in `../index.css` (`@theme`). Names are stable; values are look A.

| Token (utility suffix)                                               | Value      | Use                                                                                                         |
| -------------------------------------------------------------------- | ---------- | ----------------------------------------------------------------------------------------------------------- |
| `bg-page`, `bg-card`, `bg-danger-bg`                                 | `#f7f4ee`  | Ground: page, top bar. There are no white cards, so `bg-card` is the ground.                                |
| `bg-rail`                                                            | `#f1ece2`  | Conversation rail                                                                                           |
| `bg-hover`                                                           | `#efe9dd`  | Row hover and selected                                                                                      |
| `bg-chip`, `accent-gold-pale`, `life-work-bg`                        | `#ece3d2`  | Chips, running chip, tracks                                                                                 |
| `bg-menu`, `bg-edit`                                                 | `#fdfbf7`  | Menus, dialogs, toasts, edit fields                                                                         |
| `text-primary`, `bg-button-primary`                                  | `#1f1c18`  | Ink: text, primary button                                                                                   |
| `text-secondary`                                                     | `#4a443b`  | Supporting text, nav                                                                                        |
| `text-muted`, `text-dim`, `border-strong`                            | `#62594d`  | Meta, labels, secondary-button and field line                                                               |
| `accent-umber`, `accent-gold-dark`, `border-focus`, `life-work-text` | `#8a5a1f`  | The one accent: links, ghost buttons, timers, focus ring, chart line (hover `accent-umber-hover` `#5e3c1b`) |
| `accent-gold`                                                        | `#c89b63`  | FILL only (dots, chart fill). Never text.                                                                   |
| `accent-gold-soft`                                                   | `#e5d6bc`  | Undo text on the ink toast                                                                                  |
| `accent-red`                                                         | `#a8452c`  | Delete text only (and a field error)                                                                        |
| `text-nontext`, `text-disabled`                                      | `#8c8270`  | Empty circles, axis lines, disabled                                                                         |
| `border-default`, `border-subtle`                                    | `#ddd5c6`  | The single hairline                                                                                         |
| `border-menu`                                                        | `#cfc6b6`  | Menu surface border                                                                                         |
| `scrim`                                                              | ink at 35% | Behind dialogs                                                                                              |

Menu surface = `bg-menu` + 1px `border-menu` + `shadow-floating`
(`0 8px 24px rgba(31,28,24,.14)`), used for menus, dialogs, drawers and
nothing else. The toast is the one exception: ink with an `accent-gold-soft`
Undo (`#e5d6bc` on ink is 11.9:1).

`note-*` (board tints) and `life-personal-*` are unchanged warm tints.

Contrast (checked): muted on ground 6.3, on chip 5.4, on hover 5.7; umber on
ground 5.4, on chip 4.6, on hover 4.9; red on ground 5.4; ground on ink 15.5.
Gold on ground is 2.3, which is why gold is fill only.

Radius: `rounded-sm` 4 (inputs), `rounded-lg` / `rounded-md` 8 (buttons, menus),
`rounded-pill` 14 (chips). Space steps: 4 8 12 16 24 32 48.

### Type roles

12px (`text-xs`) is the floor; there is no `text-micro`, `text-tiny` or
`text-label`. Sentence case everywhere; no `uppercase`, no letter-spacing
(only `tracking-display` on the page title).

| Role            | Primitive                              | Rendered              |
| --------------- | -------------------------------------- | --------------------- |
| Page title      | `Heading variant="display"`            | Fraunces 36/1.15, 400 |
| Section heading | `Heading variant="section"` / `"hero"` | Inter 20/1.3, 600     |
| Row title       | `Text variant="body-strong"`           | 15, 500               |
| Body            | `Text variant="body"`                  | 15/1.5                |
| Label           | `Text variant="label"`, `SectionLabel` | 13, 600, muted        |
| Small / meta    | `Text variant="muted"`                 | 13, muted             |
| Floor           | `Text variant="micro"` / `"dim"`       | 12                    |

Fraunces is for the page title and Journal entry text only: `EntryTextarea` (the Journal editor's text box). A
`NoteMarker` is the small numbered marker on an entry line that points to its
margin note. Everything else is Inter. Utilities: `text-xs` 12,
`text-body-sm` 13, `text-sm` 14, `text-prose` 15, `text-hero` 20,
`text-display` 36.

### Sizes

Buttons, icon buttons, inputs and selects are at least 44px tall
(`min-h-11`, `h-11 w-11`). List rows (`OptionRow`) are at least 56px. Body
text is 15px / 1.5 on the ground. The global focus ring is
`2px solid umber`, offset 2px.

### Primitives in look A

- `Button`: `primary` ink on ground; `secondary` 1px muted border; `ghost` and
  `text` umber words; `danger` and `danger-text` red text only. `gold` renders
  as primary and `gold-outline` as an umber outline (kept so callers compile).
- `Chip`: neutral chip tint; `gold` is the accent (umber border and text);
  `outline` is dashed (skipped); pill radius.
- `Card`: no box. Transparent on the ground; `default` has a top hairline
  only. Keeps its props API.
- `Field` / `Input`: 44px, label 13/600 muted, 1px muted line.
- `Toast`: ink, bottom-left, Undo in `accent-gold-soft`. `Drawer` and `Modal`
  use the menu surface.
- `Divider`: the hairline (both variants).
- `RowButton` / `ChipButton`: the chromeless left-aligned open control of a card (`stretch` makes the whole card the hit area, so the card draws the focus ring), and a chip that toggles (a tag filter) with a 44px hit area.

## Raw interactive elements

`design-system/no-raw-interactive` runs app-wide. Files that still contain raw
`<button>`, `<input>`, `<select>`, `<textarea>`, `<a>` are listed in the
baseline file `frontend/eslint-rules/raw-interactive-baseline.json`; for those
files the rule only warns. Any other file gets an error. Each page issue
removes the files it migrates from the baseline, so the list only shrinks.

## Adding a primitive

Base its API on repeated real usage, not speculation. Add a test in
`src/__tests__/`. Off-system styling in `src/ui` fails lint immediately.

## Enforcement

`design-system/no-off-system-utilities` runs as an error across all of
`frontend/src` (see `frontend/eslint.config.js`). There is no allowlist. Adding
a banned utility fails `npm run lint`. The raw-interactive rule is described
above.
