# The weeks

The heart of the app: about twelve weeks, one row each, five weekday cells and a wide weekend. Colour is a
want. Dotted is "nothing I know of". Movement is cost.

| File              | What it does                                                                                              |
| ----------------- | --------------------------------------------------------------------------------------------------------- |
| `WeeksScreen.tsx` | The whole thing: weeks, tray, sheet, and pick-up-and-carry. Controlled; the app fills in through props.   |
| `Weeks.tsx`       | Draws rows. Every block is a motion layout element keyed by its piece, so a moved piece glides.           |
| `TrySheet.tsx`    | What one yes takes: headline, lost pieces (dashed), one money line that opens a bar, Yes and No.          |
| `Want.tsx`        | One want on its own: its pieces, what each rests on, and change day, rename, remove.                      |
| `layout.ts`       | Pure: pieces to grid rows. Weekend tracks are sized by what each day holds. Tested.                       |
| `cost.ts`         | Every weekend's cost for one yes, via `days`' `everyWeekend`, plus what leans and what closes up. Tested. |
| `words.ts`        | Every sentence the weeks say. Tested.                                                                     |
| `demo.ts`         | Meera with invented money, for the sample page.                                                           |

## How a yes is carried

- **Drag** (finger or mouse): the block follows the pointer through a motion value, no React render per
  frame. On a touchscreen it rides above the finger so the week under it stays visible. Row bands are
  measured once at pick-up; React renders only when the weekend under the block changes.
- **Tap, then tap a weekend**: each week becomes one big button. A mouse previews on hover.
- **Keyboard**: Enter on the block, arrow keys walk the weekends (each previews), Enter puts it there and
  focus lands on Yes. Escape puts it back.

While held, every weekend quietly shows its cost: what it would push lifts and leans, what it would land on
closes up (hatched). Over a weekend, the real pieces slide to their new days and lost ones fly into the sheet.
Reduced motion: changes are instant, with a brief highlight on what moved.

Motion uses transform and opacity only and never `popLayout` (it injects a style tag, which the CSP forbids).

## What the app hands in

`WeeksScreen` knows nothing of saving, starting or keeping. The app (`../app`) passes:

| Prop                     | What it is for                                                                               |
| ------------------------ | -------------------------------------------------------------------------------------------- |
| `onItems(next, said)`    | Every change, with a sentence for the Undo line.                                             |
| `prompt`                 | The line over the tray at rest.                                                              |
| `panel`                  | Takes the resting sheet's place: a step of starting, keeping, bringing things in.            |
| `cover`                  | Takes any sheet's place, even a try: "What leaves this device".                              |
| `proposal`, `onProposal` | Something said in the box, tried as if yes; the sheet asks Yes or No.                        |
| `onVerdict`              | What the current try takes, so the app can ask for a missing figure.                         |
| `tryExtra`, `wantExtra`  | Added to the try sheet (the money question) and to a want (what left this device about it).  |
| `onDay`                  | Picking a day for something with none: every day becomes a button.                           |
| `fresh`, `landing`       | Blocks that just arrived grow in; those flying from the say box stay hidden until they land. |
