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

- **First visit** opens Meera's made-up weeks: "Meera wants to go to Goa. Put it on a weekend." Once she has
  seen what it takes, "Now yours." starts the person's own: what they want, when, then what else is coming
  (say it, connect Google, drop a file). Coming back opens their weeks at once.
- **The box** reads on the device (`reading`'s `readHere`) and the blocks fly from the words into the weeks.
  When the device can't read it, the person sees the exact covered copy, can cover or uncover any word, and
  only "Ask Claude" sends it. That needs the invite link (`#code=…`, kept on the device). Without Claude they
  place it by hand. Each item keeps the copy that left for it.
- **Money** appears only when a yes has a price, and asks for the one missing figure (bank, pay, a usual week).
  Prices are in the person's currency, guessed from the browser's region; India first.
- **Mail and calendar** are read in the browser with a read-only Google token held in memory
  (`apps/web/src/google`). It reports what it looked at and what told it something, and asks about what it
  wasn't sure of, one at a time. Calendars, statements and saved mail can be dropped in instead. Without a
  Google client id the app offers files only.
- **Storage** is one record in IndexedDB (`app/db.ts`, `app/saved.ts`). Every change can be undone (Undo,
  Ctrl+Z). "Keep these weeks" locks them into the vault and shows a code, a QR and a link; opening the link
  on another device opens the same weeks and keeps both in step.
- **"What leaves this device"** is built from what the app really did: each sentence sent to Claude, the
  keep, what was read from Google or files. "Save a copy", "Open a copy", and "Delete everything" (the
  browser's copy and the kept one).
- **Installable**: `public/manifest.webmanifest`, icons drawn from day blocks, and `public/sw.js`, which opens
  the app offline and takes Android shares. A share is a POST to `/share` that only the service worker reads;
  it keeps the text in IndexedDB and opens the app with it in the box. The Worker never reads its body.

Local try-out: `npm run build`, then
`npx wrangler dev --cwd apps/web --port 8787 --var INVITE_CODES:test`. Add `?today=2026-12-17` to fix the
date and `?theme=dark` to force a theme.

## Promises the code must keep

1. Mail, statements and calendars are read on the device. They never reach our server or Claude.
2. Amounts never leave the device readable.
3. The person can see the exact copy of anything sent to Claude.
4. The server cannot read a kept record or reset a lost key.
5. Nothing anyone writes is logged.
6. The page can talk only to us and to Google's read APIs (`worker/headers.ts`).
7. A blank day means "nothing I know of", never "free".
