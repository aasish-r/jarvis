# The new Jarvis

Every yes takes something from something else you want. Jarvis shows you what, while you can still change it. Why: [`docs/vision/README.md`](../docs/vision/README.md). Plan: [`docs/vision/plan.md`](../docs/vision/plan.md).

Built on the `next` branch, apart from today's app.

| Where | What |
| --- | --- |
| `packages/days` | What moves, what loses its place, what the money says. Pure rules. |
| `packages/reading` | A sentence to items, on the device first. |
| `packages/masking` | Hides private details before anything leaves. |
| `packages/mail` | Mail, statements and calendars to items, on the device. |
| `packages/vault` | Locks weeks with a key only the person holds. |
| `apps/web/src` | The app. |
| `apps/web/worker` | The server: sends masked sentences to Claude, stores locked records. |

```
npm ci
npm run check     # lint, types, tests, build
npm run dev       # the app; run `npm run preview -w web` beside it for the API
npm run e2e       # journeys in a real browser
npm run deploy
```

## Promises the code must keep

1. Mail, statements and calendars are read on the device. They never reach our server or Claude.
2. Amounts never leave the device readable.
3. The person can see the exact copy of anything sent to Claude.
4. The server cannot read a kept record or reset a lost key.
5. Nothing anyone writes is logged.
6. The page can talk only to us and to Google's read APIs (`worker/headers.ts`).
7. A blank day means "nothing I know of", never "free".
