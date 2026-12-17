# The new Jarvis

Every yes takes something from something else you want. Jarvis shows you what, while you can still change it. Why: [`docs/vision/README.md`](../docs/vision/README.md). Plan: [`docs/vision/plan.md`](../docs/vision/plan.md).

Built on the `next` branch, apart from today's app.

| Where              | What                                                                 |
| ------------------ | -------------------------------------------------------------------- |
| `packages/days`    | What moves, what loses its place, what the money says. Pure rules.   |
| `packages/reading` | A sentence to items, on the device first.                            |
| `packages/masking` | Hides private details before anything leaves.                        |
| `packages/mail`    | Mail, statements and calendars to items, on the device.              |
| `packages/vault`   | Locks weeks with a key only the person holds.                        |
| `apps/web/src`     | The app. How it fits together: below.                                |
| `apps/web/worker`  | The server: sends masked sentences to Claude, stores locked records. |

```
npm ci
npm run check     # lint, types, tests, build
npm run dev       # the app; run `npm run preview -w web` beside it for the API
npm run e2e       # journeys in a real browser
npm run deploy
```

## The app

One screen of weeks, one box to say anything (`apps/web/src/app/App.tsx`).

- **First visit** opens Meera's made-up weeks, said first in so many words ("An example", "Meera is made up"):
  "Meera wants to go to Goa. Put it on a weekend." Yes can be undone with a tap, and "Start mine" is always at
  the top. Starting asks what they want, when, then what else is coming (say it, connect Google, drop a file).
  Coming back opens their weeks at once, with one quiet line when something in the next two weeks is worth
  knowing (two wants on one day, a plan that lost its place, a bill that won't clear before payday), and none
  when nothing is.
- **The box** reads on the device (`reading`'s `readHere`) and the blocks fly from the words into the weeks. The
  line at the top says what was understood, with its day ("Friend wedding in Kochi, Sat 23 Jan."), so nothing
  typed goes in unseen. Places and names it is sure of are written the way they are spelt ("Trip to Coorg",
  "Lunch with Ravi"); every other word stays as typed. A price with no day (a scooter) waits in the tray with its price; a tap shows what the
  money says. When the device can't read it and Claude can really be asked (the invite link, `#code=…`, and the
  server offering it), the person sees the exact covered copy, today's date that goes with it, and the names of
  their wants covered the same way; they can cover any word, and only "Ask Claude" sends it. Otherwise no copy is shown: "I couldn't place that. Put it on a day yourself?", with the words ready to
  edit and the weeks open to tap.
- **The weeks**: tap a block to change or remove it. A week's date, or a block too small for its name, opens that
  week in place, a line a day with names and hours, and bills and pay on their days, quietly. A yes tried and not
  yet answered, and anything waiting for "When?", survive a reload. A try that lands on whole days already spoken
  for says what a yes would make the person miss ("You’d miss Bros wedding Jaipur and one Marathon training.").
- **Money** appears only when a yes has a price, and asks for the one missing figure (bank, pay, a usual week).
  Its line opens "how it adds up": exactly what was counted, each with where it came from, and the sum, which is
  the line. A tap on any part changes or removes it, and the line follows at once. Prices are in the person's
  currency, guessed from the browser's region; India first.
- **Mail and calendar** are read in the browser with a read-only Google token held in memory
  (`apps/web/src/google`). It reports what it looked at and what told it something, then what it found in two
  plain groups (what is now in the weeks, and money), and "3 I couldn’t read": the mails that looked like money
  or a booking and said nothing it could read (sender, day, what it seemed to be), each with "Add it myself". It
  asks about what it wasn't sure of, one at a time. Calendars, statements and saved mail can be picked instead. Without a Google
  client id the app offers files only. Files that come from outside (dropped on the page, or shared from another
  app) are read here and shown first; they join only with "Add it".
- **Storage** is one record in IndexedDB (`app/db.ts`, `app/saved.ts`). Every change can be undone (Undo,
  Ctrl+Z). "Keep these weeks" locks them into the vault and shows a code, a QR and a link. A link or a typed code
  never opens weeks by itself: it shows what is inside ("Weeks with 14 things, last changed today:" and the first
  few names), says that whoever has the link sees everything, and asks "Are these yours?". An empty keep says
  "Only open them if you made them." This device's own things go along only if
  the person chooses "Bring my … too", and a keep the device already has is replaced only with its code on
  screen. A link that can't open says why, on any device.
- **"What leaves this device"** is built from what the app really did: each sentence sent to Claude, recorded as
  it leaves with the date and what came of it (used, nothing found, not used, stopped by our server, no answer),
  the keep (and, when it was opened from someone's link, that they hold its code too) and where amounts are, and
  each time Google or a file was read. Each sentence is true in each state: nothing kept or kept, Claude on or
  not, mail connected or not. "Save a copy", "Open a copy", and "Delete
  everything" (the browser's copy and the kept one; from its first moment nothing is saved again, and it waits
  until the browser has deleted the database).
- **If the page breaks**, an error boundary still offers Reload, "Save a copy" and "Delete everything". Nothing
  about the error is sent.
- **Installable**: `public/manifest.webmanifest`, icons drawn from day blocks, and `public/sw.js`, which opens
  the app offline and takes Android shares. A share is a POST to `/share` that only the service worker reads;
  it refuses one that shows it came from a page on another site, but a page can hide that, so every share is
  treated as possibly sent by a page. The text and any files wait in IndexedDB, and the app changes nothing (not
  the weeks, not the box, not which weeks are open): it shows what was shared, says "It may not have come from
  you. If you didn’t share it, tap Not now.", and uses it only when the person chooses. The Worker never reads
  its body.

Local try-out: `npm run build`, then
`npx wrangler dev --cwd apps/web --port 8787 --var INVITE_CODES:test`. Add `?today=2026-12-17` to fix the
date and `?theme=dark` to force a theme.

The journeys (`npm run e2e`) expect that server on port 8802 (or `E2E_URL`). An invite may make only ten keeps a
day and the journeys make more, so give the server several invites and the journeys the same list:
`--var INVITE_CODES:test,j1,…,j15` with `E2E_INVITES=test,j1,…,j15`. Start from an empty `--persist-to` folder
(`E2E_STATE` points the journeys at it).

## Promises the code must keep

1. Mail, statements and calendars are read on the device. They never reach our server or Claude.
2. Amounts never leave the device readable.
3. The person can see the exact copy of anything sent to Claude.
4. The server cannot read a kept record or reset a lost key.
5. Nothing anyone writes is logged.
6. The page can talk only to us and to the Google addresses it reads mail and calendars from (`worker/headers.ts`).
   The browser can't tell a read from a write at those addresses, so this holds because no script but ours runs.
7. A blank day means "nothing I know of", never "free".
