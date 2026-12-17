# reading

A sentence to items. The device reads it first; Claude is asked only when the device is not sure and the person has seen the exact copy that would leave.

| Layer                        | Where                              | What it does                                                                                 |
| ---------------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------- |
| `readHere(text, ctx)`        | `src/here.ts`                      | Reads on the device, no network. Returns `null` when not sure.                               |
| `hide(text, items, choices)` | `src/hide.ts`                      | The masked copy (`segments` for the screen, `body` to send), plus `restore`. Uses `masking`. |
| `answerRead(raw, server)`    | `src/server.ts` (`reading/server`) | The Worker's checks and the Claude call, apart from Cloudflare so they can be tested.        |
| `read(text, ctx, opts)`      | `src/read.ts`                      | Here first; with `send`, the masked copy to `/api/read`; the answer checked again here.      |
| `checkReply`, `toReading`    | `src/wire.ts`                      | Strict checks on Claude's answer, then items with real values, on the device.                |

## What the device reads

Trips and events with a day or a range (`15-17 jan`, `28 dec - 3 jan`, `12/01` day first, `23 and 24 jan`, `this/next weekend`, a weekday, `tomorrow`), rhythms (`on saturdays`, `every tuesday and thursday`, `daily`, `3x a week`, `from 16 jan`, `till 13 feb`, `for 6 weeks`), money (`28k`, `1.5 lakh`, `₹1,20,000`, `$2,000`, `rent 22000 on the 1st`, `salary 92k on last day of month`, `I have 64,200 in the bank`, `I spend 3-5k a week`), lengths (`5 hours`, `90 mins`, `5-6pm`), and whether it is settled (`maybe`, `thinking of`, `should I`, `what if` or a question mark mean not yet).

- **Years.** A day with no year is the next one. A day in the last two months declines rather than jump a year: "party on 8 dec", said on 17 December, is probably the past.
- **Next weekend** is the weekend of next week (weeks run Monday to Sunday); **this weekend** is the coming one. A weekday alone is the next one after today. People disagree about "next weekend"; this is the reading we picked.
- **Hours** are given only when said or well known: a run 1, a long run 2.5, gym 1, dentist 1, dinner 2, lunch 1.5, a party 4. Trips, weddings, races and places take whole days (`hours: null`). Payments and balances take none (`0`). Anything else with a day and no length declines.
- **Linking.** A rhythm joins the want it serves: "long runs" joins a race in the same sentence or one already kept; "shop hours" joins "Shop opens" by the shared word; "till the race" and "for the shop" name it. An explicit "till the X" that matches nothing declines.
- **Vague times** ("mid-january", "soon", "sometime", "a weekend in X", "next month") give `when: null` with `ask: "when"`. A thing with no time at all asks too.
- **Declines** on anything it cannot place: "or", "every other", past tense ("paid", "went"), changes ("rent goes up", "moved to friday"), debts, a "10k" that may be a race, a phone number or card in the sentence, leftover digits or time words it did not understand. Declining is the point: a wrong date is worse than asking.

## How well it reads

`eval/sentences.json` holds 40 invented sentences with the expected items; `eval/heldout.json` 20 more.

| Set                            | Right                   | Declined | Wrong |
| ------------------------------ | ----------------------- | -------- | ----- |
| 40 sentences, device           | 40                      | 0        | 0     |
| 20 held out, device, first run | 15                      | 4        | 1     |
| 20 held out, device, now       | 15                      | 5        | 0     |
| Either set, Claude             | not run yet: no API key |          |       |

Read these honestly. The 40 were written while the reader was being tuned, so 40 of 40 flatters it. The held-out 20 were written after and run once untouched: one was wrong ("rent goes up to 24k from feb" became a new item), and the fix (decline changes to existing things) means that set is no longer truly held out. Real typing will find more. Every test in `test/here.test.ts` asserts zero wrong on both sets.

```
node packages/reading/eval/run.mjs                      # device, the 40
node packages/reading/eval/run.mjs heldout.json         # device, the 20
READ_URL=http://localhost:8787/api/read INVITE_CODE=… node packages/reading/eval/run.mjs --claude
```

The Claude run sends every sentence, even ones the device reads, so it measures Claude alone. It needs `ANTHROPIC_API_KEY` and `INVITE_CODES` in the Worker (`apps/web/.dev.vars`) and `npm run preview -w web`.

## The server

`POST /api/read` takes a `ReadRequest` and, in this order: refuses a body over 16 KB; a malformed request (400); a code not in `INVITE_CODES` (403, every code compared by SHA-256 digest with no early exit); a sentence over 2 KB (413); anything `masking.leaks` still finds in the text or a want title: a contact, a code, a long number or any money figure (422, nothing counted); no API key (503); the daily limit per code from the `Limits` Durable Object (429). Then one call to `claude-haiku-5-5` with structured outputs (`effort: "low"`, `max_tokens: 4000`), a refusal or a cut-off answer gives 502, and the answer is checked strictly: every field, no extra keys, real days near today, at most one kind of `when`, placeholders only ones that were sent, no figure in a title. Anything else is 502 `unreadable`; nothing half-checked becomes an item.

Nothing logs: not the sentence, not Claude's answer, not an error's message. The SDK runs with `logLevel: "off"`.

## Privacy, in true words

- Want ids leave as stand-ins (`w1`), and come back mapped on the device.
- Amounts never leave readable: they go as `[[AMT1]]` and are turned back into figures on the device.
- Names leave as placeholders only when they look like names: capitalised and not an everyday word, or right after "with", "to", "in", "at", "from" and the like. **A lower-case name with no such clue goes out as typed** ("goa trip, ravi is coming"). The screen shows the person the exact copy, and they can tap any word to hide it.
- Claude still sees what the sentence is about: "a trip with [[NAME1]] on these dates" is not anonymous.
