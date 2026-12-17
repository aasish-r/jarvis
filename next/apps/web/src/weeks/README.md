# The weeks

The heart of the app: about twelve weeks, one row each, five weekday cells and a wide weekend. Colour is a
want. Dotted is "nothing I know of". Movement is cost.

| File              | What it does                                                                                                                                                                                                                           |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `WeeksScreen.tsx` | The whole thing: weeks, tray, sheet, and pick-up-and-carry. Controlled; the app fills in through props.                                                                                                                                |
| `Weeks.tsx`       | Draws rows. Every block is a motion layout element keyed by its piece, so a moved piece glides. A week's date opens that week in place.                                                                                                |
| `TrySheet.tsx`    | What one yes takes: headline, lost pieces (dashed), one money line that opens "how it adds up", Yes and No.                                                                                                                            |
| `Want.tsx`        | One want on its own: its pieces, what each rests on, and change day, amount, rename, remove.                                                                                                                                           |
| `amount.ts`       | An amount as typed ("52k", "1.2 lakh", "3k to 5k"), read on the device.                                                                                                                                                                |
| `layout.ts`       | Pure: pieces to grid rows. Weekend tracks are sized by what each day holds; a row grows when things stack. Money is listed per week, not drawn. Tested.                                                                                |
| `cost.ts`         | Every weekend's cost for one yes, via `days`' `everyWeekend`, plus what leans and what closes up. Tested. Also `isPurchase` (a price with no day) and `edited` (a change by hand makes an imported item the person's own, `ref` kept). |
| `words.ts`        | Every sentence the weeks say. Tested.                                                                                                                                                                                                  |
| `demo.ts`         | Meera with invented money, for the sample page.                                                                                                                                                                                        |

## How a yes is carried

- **Drag** (finger or mouse): the block follows the pointer through a motion value, no React render per
  frame. On a touchscreen it rides above the finger so the week under it stays visible. Row bands are
  measured once at pick-up; React renders only when the weekend under the block changes.
- **Tap, then tap a weekend**: each week becomes one big button. A mouse previews on hover.
- **Keyboard**: Enter on the block, arrow keys walk the weekends (each previews), Enter puts it there and
  focus lands on Yes. Escape puts it back.
- **A price with no day** (a scooter) is never carried: a tap weighs it for money alone, and Yes buys it.

While held, every weekend quietly shows its cost: what it would push lifts and leans, what it would land on
closes up (hatched). Over a weekend, the real pieces slide to their new days and lost ones fly into the sheet.
Reduced motion: changes are instant, with a brief highlight on what moved.

Motion uses transform and opacity only and never `popLayout` (it injects a style tag, which the CSP forbids).

## Reading a week

Weekday blocks are colour only. A tap on a week's date, or on a block too small for its name, opens that week
in place: a line a day, each block with its name and its hours. The blocks are the same layout elements as in
the row, so they glide from their cells to their lines and back. A tap anywhere in it, the date again, or Escape
closes it. Tapping a named block opens it ready to change or remove.

Money takes no time, so it has no block. An opened week lists it quietly on its day, in words ("Card bill
−₹18,430", "Salary +₹61,000"); a tap opens it to change its amount or day, or remove it.

When things stack on one day (a plan, a trip being tried, a run), the row grows so each lane stays one line of
readable type. A plan that runs past Sunday points on at its end and is taken up, notched, at the start of the
next row, so Saturday to Monday reads as one plan.

## What the money says, and how it adds up

The money line under a try names the month it speaks for ("₹43,600 left in January", "January gets tight", or,
when short, "₹20,300 short by 30 Dec": how far below zero it goes by its lowest day). A tap opens how it adds up:
exactly the parts `days`' `moneySum` counted, each with where it came from and when it counts ("HDFC Bank, 15
Dec", "8 Jan · Card statement, 14 Dec", "This yes, paid 17 Dec"), then the sum, which is the line's figure. A tap
on a part changes its amount or removes it (the try itself can be changed, not removed), and the line follows at
once. A unit test holds every weekend of the sample to it: the parts are the verdict's money and add up to its
figure.

A try that lands on whole days already spoken for says what a yes would make the person miss: "You’d miss Bros
wedding Jaipur and one Marathon training."

## What the app hands in

`WeeksScreen` knows nothing of saving, starting or keeping. The app (`../app`) passes:

| Prop                      | What it is for                                                                               |
| ------------------------- | -------------------------------------------------------------------------------------------- |
| `onItems(next, said)`     | Every change, with a sentence for the Undo line.                                             |
| `prompt`                  | The line over the tray at rest.                                                              |
| `panel`                   | Takes the resting sheet's place: a step of starting, keeping, bringing things in.            |
| `panelWithTray`           | Keeps the tray and what has no day in sight under the panel ("What else is coming?").        |
| `cover`                   | Takes any sheet's place, even a try: "What leaves this device".                              |
| `proposal`, `onProposal`  | Something said in the box, tried as if yes; the sheet asks Yes or No.                        |
| `onVerdict`               | What the current try takes, so the app can ask for a missing figure.                         |
| `tryExtra`, `wantExtra`   | Added to the try sheet (the money question) and to a want (what left this device about it).  |
| `onDay`                   | Picking a day for something with none: every day becomes a button.                           |
| `fresh`, `landing`        | Blocks that just arrived grow in; those flying from the say box stay hidden until they land. |
| `initialTried`, `onTried` | The yes on show and not yet answered, so the app can keep it across a reload.                |
| `label`, `editTries`      | The main landmark's name; whether a tried yes offers "Change or remove" (off on the sample). |
