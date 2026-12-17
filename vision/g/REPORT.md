# Direction G: agents ask first

Sketch; all data invented. The rules run on page load and in Node (18 of 18 hold).

## The exchange in five lines

1. Agent → Jarvis: `ask_first {offer: {what, payee, hold, hold_until, from, to}, options: [{id, amount_inr, pay_on}]}`, one to three ways to pay.
2. Jarvis → agent: `{answer: "wait", ask, check_back}`, always the same shape; or `yes` at once under a standing permission.
3. Jarvis → Meera: what each option does to her month. She picks one, and what gives.
4. Jarvis → agent: `{answer: "yes", option, permit, pay_by}`, `{answer: "no"}` or `{answer: "cheaper"}`. The agent re-checks with `{ask}` before taking money.
5. Bank → Jarvis: the debit is matched to the permit and her plan updates. Nobody logs it.

## What still leaks

- `wait` under a standing permission that usually says yes means something is tight.
- How quickly she answers, and that a yes was withdrawn early.
- Which option she chose; `cheaper` says price mattered.
- Over months of real offers, her yes/no pattern approximates her means.
- Two people: an easy date that loses tells you it suited the other less, not why.

A Jarvis that simply answers yes/no gives away her spendable amount to the rupee in 18 asks. With the rules, 100 asks return byte-identical replies at three different balances.

## If agents don't ask

Jarvis sees the purchase only at the bank, after the fact. Lies about price and stale yeses are likewise caught, not prevented. Agents would want to ask if the yes were the thing that makes payment work: a capped, single-use payment authority minted from the permit, so no permit means no money.

## What could ship first

Read-only bank visibility plus `ask_first` as an MCP tool for agents the person already runs herself: the over-her-line ask and the consequence-named screen first, standing permissions second.

## Not checked

- Any real agent, MCP client, bank feed or payment rail. Whether a capped one-time mandate can carry a permit is assumed.
- Matching bank narrations to payees; an agent naming a false payee.
- The two-person match is one function seeing both lists; no private-comparison protocol is built.
- Whether consequence-named choices reduce blind approval; the 97% figure's source.
- Colluding agents pooling answers; partial refunds; shared accounts.
- Screen readers and keyboard use.
