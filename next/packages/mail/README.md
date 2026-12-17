# mail

Mail, bank statements and calendars turned into items for a person's weeks, entirely on their device. Nothing in this package uses the network; `apps/web/src/google` fetches from Google into the same browser tab and hands the results here.

A wrong balance is worse than none. Every reader here says nothing, or asks, when it isn't sure.

## Use

```ts
import { readLetter, readIcs, readStatement, readEml, readMbox, toItems } from "mail";

const facts = letters.flatMap(readLetter); // Letter[] from Gmail, .eml or .mbox
facts.push(...readIcs(icsText, { timeZone, from, to }));
facts.push(...readStatement(csvText, { ref: file.name, account: "HDFC Bank account ••4821" }).facts);
const found = toItems(facts, { today, items: myItems, looked: letters.length });
// found.items → merge(myItems, found.items) from "days"; found.unsure → questions, never facts
```

## What is read

**Mail.** In Gmail, only mail matching a narrow search: from about 60 bank, card, travel, ticket, bill, loan, insurance and investment brands, or with words like "debited", "amount due", "PNR" or "booking confirmed", from the last 100 days, leaving out Gmail's Promotions and Social tabs (`apps/web/src/google/gmail.ts › query`). From each mail: the sender, the subject, the date, the plain and HTML text. Attachments are never fetched.

Who sent a mail decides what it may say:

| Sender                                      | What it may say                                                                    |
| ------------------------------------------- | ---------------------------------------------------------------------------------- |
| A bank                                      | Payments out and in, the account balance, a card bill, an EMI or SIP still to come |
| A card issuer                               | Card charges, refunds, the card bill, a payment received                           |
| An airline, rail, bus, hotel or ticket site | Bookings and cancellations                                                         |
| A biller, lender, insurer or fund house     | A bill, EMI, premium, SIP or renewal still to come                                 |
| A wallet, FASTag, a shop, anyone else       | Nothing, except a booking in schema.org markup, which becomes a question           |

The sender is the domain the person's own mail provider says signed the mail (`Authentication-Results: dkim=pass`, the top one only). A look-alike `From` signed by someone else tells us nothing. Without that header (some exported files), the `From` address is believed.

How a mail is read:

1. Schema.org markup first (JSON-LD and microdata): flight, train, bus, hotel, event, car and table reservations, and unpaid invoices.
2. Then the visible text. The HTML is read by a small tag reader (no DOM, no `innerHTML`); hidden text such as preheaders is skipped. A table's header row is paired with its value row.
3. Quoted replies and footers ("never share your OTP", disclaimers) are dropped.
4. A figure counts only when the bank's own verb ("debited", "credited", "spent", "using your card for") points at it, outside the payee's own words. Figures after "up to", "worth", "limit", "outstanding" never count. Two different payments in one mail: nothing.

**Statements.** CSV, tab or semicolon files. Columns are found by their names (date, narration or description, withdrawal and deposit, or amount with Dr/Cr, balance), after any preamble rows. Dates are day-first unless the file itself shows months first; if it shows both, nothing is read and the screen says why.

**Calendars.** `.ics` files and the person's primary Google calendar, the next 12 weeks. Weekly and monthly repeats stay one rhythm with their skipped and moved days. Other repeats (every other week, yearly) are written out inside the days asked for. Cancelled and declined events and working-location entries are left out. "Show as available" events take no time.

## What is kept

Facts, never bodies. A fact holds an amount, days, a short label (a payee in words, with the bank's codes taken off: `BIL*TATAPOWER ELECTRICITY` is "Tatapower Electricity", and `BIL*`, `UPI-`, `NEFT`, `IMPS`, `ACH`, `POS`, card numbers, handles and references go; an account as "HDFC Bank account ••4821"; a booking's title and code), the sender's brand name and the mail's id. No email address, no whole subject, no message text. The letters themselves are only in memory while they are read; the caller should drop them afterwards. A payee label can be part of a UPI handle (before the `@`) when the bank names no one.

`toItems` turns facts into items, each with a `basis` saying in plain words what it rests on:

| Item                         | From                                                                                                                       | Shape                                                                                                                                                     |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| One per account: its balance | The newest reading in the last 7 days                                                                                      | `have: true`, dated the reading day, carried forward by bills, money in and moves told after it (everyday payments are left to the rules' own daily walk) |
| Monthly income               | Same source, similar amount (within a fifth), 24 to 37 days apart, 2 or more times                                         | A rule with `at`: the date it lands when that is the same each month (the 28th stays the 28th), else its latest usual day; its lowest amount              |
| Monthly bill                 | The same, for payments                                                                                                     | A rule with `at`: the same date each month, else its earliest usual day; its highest amount                                                               |
| A due                        | A bill, EMI, premium or renewal still to come, not yet paid                                                                | `{ from: due }`, `hours: 0`                                                                                                                               |
| A booking                    | Bookings not cancelled and not over                                                                                        | Whole days (a show or a table takes its hours); price paid on the booking day; a stay inside a trip joins the trip                                        |
| A calendar event             | Events and rhythms                                                                                                         | Its days and hours                                                                                                                                        |
| Everyday spending            | Payments in the 12 weeks before this one, without bills, moves, investments or any single payment bigger than a usual week | `[low, high]` per week: the middle half of the weeks that have any payment. Left out when fewer than 6 weeks do.                                          |

Doubted facts (a forwarded mail, an unknown sender) and conflicts (a balance the person typed themselves, a balance that goes below zero, income on no steady day) come back in `unsure` as questions.

One payment told twice (an alert and a statement line, or two banks) counts once: the same amount within 2 days from different sources. The same amount leaving one account and arriving in another within a day is a move, not spending or income.

## Known to be missed

- **Payments with no alert.** Many banks don't mail every UPI payment; wallet and cash spending never appear. The usual week says so in its note, and a week with no payment at all counts as unknown, not as a week that cost nothing.
- **Salary with no credit mail.** Some banks only show it in a balance jump; that isn't read.
- **Statements as PDF**, password-protected or not. Only CSV for now.
- **Foreign-currency charges** (no rupee figure in the mail).
- **Card bills that name only the minimum due**, or whose layout loses which figure is the total: nothing, rather than the wrong one.
- **Alerts with two payments**, or a payee text that itself names an amount next to a verb.
- **Hotel and flight mails with no booking code**, or in formats not seen here; a schema.org block is read whatever the sender. Events booked by text, without markup, are not read.
- **Gmail's Promotions tab** is not searched; a booking that lands there is missed.
- **Bookings for someone else** (a booking a friend made in their name and mailed you) look like the person's own unless forwarded.
- **Dates in the US order** inside mail are read day-first.
- **A biller's own short name** stays as the bank wrote it once the codes are off: "Tatapower Electricity", not "Tata Power".
- More than 1,500 matching mails in 100 days: the oldest are left.

## Tests

`npx vitest run packages/mail` — 40+ invented letters in invented formats modelled on common Indian banks, cards, airlines, rail, buses, hotels and billers, with traps: minimum due, a reversed payment, an OTP with an amount, "up to Rs 50,000", wallet and FASTag balances, a forwarded mail, a cancelled flight, a sale listing a flight, a look-alike sender. The bar is zero wrong facts. Every person, account, amount and code in them is made up.
