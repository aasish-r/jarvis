# mail

Mail, bank statements and calendars turned into items for a person's weeks, entirely on their device. Nothing in this package uses the network; `apps/web/src/google` fetches from Google into the same browser tab and hands the results here.

A wrong fact is far worse than a missed one, and a miss is never silent. Every reader here says nothing, or asks, when it isn't sure, and a money or booking mail it couldn't read is listed by sender and day so the screen can say "3 I couldn’t read".

## Use

```ts
import { readMail, readIcs, readStatement, readEml, readMbox, toItems } from "mail";

const { facts, unread } = readMail(letters); // Letter[] from Gmail, .eml or .mbox; readLetter reads one
facts.push(...readIcs(icsText, { timeZone, from, to }));
facts.push(...readStatement(csvText, { ref: file.name, account: "HDFC Bank account ••4821" }).facts);
const found = toItems(facts, { today, items: myItems, looked: letters.length, unread });
// found.items → merge(myItems, found.items) from "days"; found.unsure → questions, never facts;
// found.unread → [{ from: "OneCard", on: "2026-12-16", about: "money" }]: mails it couldn't read, no words of theirs
```

## What is read

**Mail.** In Gmail, only mail matching a narrow search: from about 60 bank, card, travel, ticket, bill, loan, insurance and investment brands, or with words like "debited", "amount due", "PNR" or "booking confirmed", from the last 100 days, leaving out Gmail's Promotions and Social tabs (`apps/web/src/google/gmail.ts › query`). From each mail: the sender, the subject, the date, the plain and HTML text. Attachments are never fetched.

Who sent a mail decides what it may say:

| Sender                                      | What it may say                                                                    |
| ------------------------------------------- | ---------------------------------------------------------------------------------- |
| A bank                                      | Payments out and in, the account balance, a card bill, an EMI or SIP still to come |
| A card issuer                               | Card charges, refunds, the card bill, a payment received                           |
| An airline, rail, bus, hotel or ticket site | Bookings, schedule changes and cancellations                                       |
| A biller, lender, insurer or fund house     | A bill, EMI, premium, SIP or renewal still to come; a fund house's SIP taken       |
| A wallet, FASTag, a shop, anyone else       | Nothing, except a booking in schema.org markup, which becomes a question           |

The sender is the domain the person's own mail provider says signed the mail (`Authentication-Results: dkim=pass`, the top one only). A look-alike `From` signed by someone else tells us nothing. Without that header (some exported files), the `From` address is believed.

How a mail is read:

1. Schema.org markup first (JSON-LD and microdata): flight, train, bus, hotel, event, car and table reservations, and unpaid invoices.
2. Then the visible text. The HTML is read by a small tag reader (no DOM, no `innerHTML`); hidden text such as preheaders is skipped. A table's header row is paired with its value row.
3. Quoted replies and footers ("never share your OTP", disclaimers) are dropped.
4. A figure counts only when the bank's own verb ("debited", "credited", "spent", "using your card for") points at it, outside the payee's own words. Figures after "up to", "worth", "limit", "outstanding" never count. Two different payments in one mail: nothing, and the mail is listed as unread.
5. **Signs.** A balance keeps its sign: a minus, "(-)", "Dr", "OD" or a bare figure in brackets is below zero, "Cr" is not, and "Dr/Cr" is not read. A balance below zero becomes a question.
6. **Money back.** A reversal, a refund or a chargeback is a negative `spent` (`back: "reversal" | "refund"`), dated the day it came back, never the day of the payment it undoes. A failed payment that took nothing is nothing; one whose debit "will be reversed" is a `back: "failed"` marker. `toItems` matches money back to the payment it undoes (same amount, same account, at most 45 days before): neither counts as spending; a failed marker removes its debit, or nothing when it matches none; a failed marker and a reversal of the same debit count once.
7. **Never spending:** a purchase turned into EMIs (its instalments come in the card bills), a price change told ahead ("will cost ₹139 from 1 February", unless the mail says when it is charged), offers and pre-approved loans, limit changes, minimum dues, a promised refund not yet back, a biller's or insurer's "payment received".
8. **Dues** add a charge the mail says is owed ("Bounce charges of Rs 590 apply"), but not one that only may come ("applicable if paid after the due date"), and not when the figure read is already the whole sum ("Please pay Rs 8,250").
9. **Accounts** are named by their last four digits, however written: "ending 1234", "ending in", "no.", "number", "x1234", "**1234", "5522 XXXX XXXX 7712". Two accounts at one bank stay two. An alert that names none is "HDFC Bank account"; beside a named account of the same bank its balance is asked about, never added.
10. **Tables.** A header row is paired with every value row under it; several rows (two cards on one statement) are read row by row, and every row must read or none is.
11. **Bookings.** Codes may be dotted or labelled ("3345.221.889", "TIN", "Booking ID", "Ticket No"), or bare after "booking". A schedule change ("rescheduled", "changed to", "New departure") moves the booking to the new day and marks it `moved`; a change with no clear new day is listed as unread, never guessed. A round trip on one code is one block ("Mumbai and back") with the fare once, routes read from airport codes or city names. Shows from a ticket site take their day and, with a time, three hours. A travel or ticket mail with dates but no code asks "IndiGo: is this booking yours?".

**Statements.** CSV, tab or semicolon files. Columns are found by their names (date, narration or description, withdrawal and deposit, or amount with Dr/Cr, balance), after any preamble rows. Dates are day-first unless the file itself shows months first; if it shows both, nothing is read and the screen says why.

**Calendars.** `.ics` files and the person's primary Google calendar, the next 12 weeks. Weekly and monthly repeats stay one rhythm with their skipped and moved days. Other repeats (every other week, yearly) are written out inside the days asked for. Cancelled and declined events and working-location entries are left out. "Show as available" events take no time.

## What is kept

Facts, never bodies. A fact holds an amount, days, a short label (a payee in words, with the bank's codes taken off: `BIL*TATAPOWER ELECTRICITY` is "Tatapower Electricity", and `BIL*`, `UPI-`, `NEFT`, `IMPS`, `ACH`, `POS`, card numbers, handles and references go; an account as "HDFC Bank account ••4821"; a booking's title and code), the sender's brand name and the mail's id. No email address, no whole subject, no message text. The letters themselves are only in memory while they are read; the caller should drop them afterwards. A payee label can be part of a UPI handle (before the `@`) when the bank names no one.

`toItems` turns facts into items, each with a `basis` saying in plain words what it rests on. A money item's basis starts with who told it and when: "HDFC Bank, 15 Dec", "SBI Card, 15 Dec: due 8 Jan", "SBI, 28 Nov: 2 months running, around the 28th". A due is dated on its due day, so a screen can show it there.

| Item                         | From                                                                                                                       | Shape                                                                                                                                                     |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| One per account: its balance | The newest reading in the last 7 days                                                                                      | `have: true`, dated the reading day, carried forward by bills, money in and moves told after it (everyday payments are left to the rules' own daily walk) |
| Monthly income               | Same source, similar amount (within a fifth), 24 to 37 days apart, 2 or more times                                         | A rule with `at`: the date it lands when that is the same each month (the 28th stays the 28th), else its latest usual day; its lowest amount              |
| Monthly bill                 | The same, for payments                                                                                                     | A rule with `at`: the same date each month, else its earliest usual day; its highest amount                                                               |
| A due                        | A bill, EMI, premium or renewal still to come, not yet paid                                                                | `{ from: due }`, `hours: 0`                                                                                                                               |
| A booking                    | Bookings not cancelled and not over                                                                                        | Whole days (a show or a table takes its hours); price paid on the booking day; a stay inside a trip joins the trip                                        |
| A calendar event             | Events and rhythms                                                                                                         | Its days and hours                                                                                                                                        |
| Everyday spending            | Payments in the 12 weeks before this one, without bills, moves, investments or any single payment bigger than a usual week | `[low, high]` per week: the middle half of the weeks that have any payment. Left out when fewer than 6 weeks do.                                          |

Doubted facts (a forwarded mail, an unknown sender, a booking with no code) and conflicts (a balance the person typed themselves, a balance below zero or that goes below zero, a balance naming no account beside a named one, income on no steady day) come back in `unsure` as questions. A schedule change never brings back a cancelled booking with the same code; codes are compared without their dots and dashes. One card's payment clears only that card's bill.

`unread` lists the mails from a sender that sends money or bookings that looked like one (a figure and a money word, or a booking word and a day) and gave nothing, unless they say nothing on purpose (an offer, an OTP, a failed payment, a price notice, a statement with nothing to pay). Each is `{ from, on, about }`: a brand name, a day and "money" or "booking". Never an address, a subject or a word of the mail.

One payment told twice (an alert and a statement line, or two banks) counts once: the same amount within 2 days from different sources. The same amount leaving one account and arriving in another within a day is a move, not spending or income.

## Known to be missed

- **Payments with no alert.** Many banks don't mail every UPI payment; wallet and cash spending never appear. The usual week says so in its note, and a week with no payment at all counts as unknown, not as a week that cost nothing.
- **Salary with no credit mail.** Some banks only show it in a balance jump; that isn't read.
- **Statements as PDF**, password-protected or not. Only CSV for now.
- **Foreign-currency charges** with no rupee figure in the mail: listed as unread.
- **Card bills that name only the minimum due**, or whose layout loses which figure is the total: nothing, rather than the wrong one, and listed as unread.
- **Alerts with two payments**, or a payee text that itself names an amount next to a verb: listed as unread.
- **A card EMI conversion's instalments** are not read as dues: they arrive inside the card bills, which are.
- **A round trip is one block**, from the first day to the last, because the days between are away; the return leg is not its own block.
- **Bookings in formats not seen here**; a schema.org block is read whatever the sender. One with dates and no code is asked about.
- **Gmail's Promotions tab** is not searched; a booking that lands there is missed.
- **Bookings for someone else** (a booking a friend made in their name and mailed you) look like the person's own unless forwarded.
- **Dates in the US order** inside mail are read day-first.
- **A biller's own short name** stays as the bank wrote it once the codes are off: "Tatapower Electricity", not "Tata Power".
- More than 1,500 matching mails in 100 days: the oldest are left.

## Tests

`npx vitest run packages/mail` — 40+ invented letters in invented formats modelled on common Indian banks, cards, airlines, rail, buses, hotels and billers, with traps: minimum due, a reversed payment, an OTP with an amount, "up to Rs 50,000", wallet and FASTag balances, a forwarded mail, a cancelled flight, a sale listing a flight, a look-alike sender. `test/world.test.ts` adds 80 more in real-world shapes (signed balances, reversals, failed payments, EMI conversions, price notices, charges on a due, reschedules, dotted and labelled codes, return legs, account forms, two-card tables, foreign currency, forwarded mail, HTML tables), each with its true facts and whether it must be listed as unread; `test/batch.test.ts` checks the batch: money back cancelling, balances that ask, bookings moved and cancelled, and what a screen can show. The bar is zero wrong facts and no silent miss. Every person, account, amount and code in them is made up.
