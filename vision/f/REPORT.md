# Direction F: share what you see

`index.html`: a working sketch on invented data. It sends nothing.

## What works

- For a misread bank mail, a wrong answer and a wrong total, the page makes random copies until one fails for the same reason, cuts it to the fewest pieces, and swaps the rest for plain round values. Typical: `Rs.8,00,000 debited`, about 100 bytes.
- "Same failure" is checked: same field wrong, same way, same steps.
- A separate check refuses to send if any real name, number, date, rounded amount or unlisted word survives. A careless copier is refused every time.
- 25 self-checks pass in Node and in the page footer, including 300 random mails. Rendered at 390 and 1280 px, light and dark: no sideways scroll, text at 4.5:1 or better.

## What still leaks

- The trigger. "Needs an amount of a lakh or more" says you received one. It cannot be removed.
- Shape: word order and number format can name a bank, and a rare bank names a person.
- Timing, network address, the fact of sharing; with few users the makers can often guess who.
- Meaning carried in other words passes the check.

## One honest sentence

"We send only the made-up copy you see on your screen, exactly as shown, and it still tells us that something like it happened to you."

Never "anonymous". The fallback, real lines, is not private, and the screen says so.

## The receiving side must

- Let only the people fixing it read it; never publish it raw.
- Keep it until fixed, 90 days at most; delete within 7 days on a receipt request.
- Keep no visitor log; never join a report to an account or support message.

## Needed in the real product

- The person's own fix as the definition of "wrong".
- Something on the device that knows what is right for a copy. Here a second careful reader stands in; without one, cutting deletes the evidence. The hard part.
- A go-between hiding the network address, delayed sending, receipts kept on the device.
- A reviewed public word list per language.

## Not checked

- Real parsers, real mail, the on-device model, or languages other than English.
- Whether people read the copy before sending.
- Screen readers; keyboard-only use.
- Uniqueness figures: invented account.
- Any server: deletion and retention are promises, not code.
