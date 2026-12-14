---
title: Money
description: Track accounts, expenses, Bills and how much you can spend before payday.
sidebar:
  order: 10
covers:
  - frontend/src/pages/Money.tsx
  - frontend/src/components/finance/**
  - frontend/src/components/TaskMoneySection.tsx
  - frontend/src/viewComponents/FinanceOverviewView.tsx
  - frontend/src/viewComponents/FinanceTrendsView.tsx
  - frontend/src/viewComponents/FinanceReviewView.tsx
  - frontend/src/viewComponents/FinanceRenewalView.tsx
  - backend/app/domains/finance/**
  - backend/app/ai/capabilities/finance.py
  - backend/app/ai/capabilities/finance_annotate.py
---

Money is your personal ledger. It keeps your bank and card accounts, your expenses sorted by Head, the Bills you expect, and one **Available** number: how much you can spend before the next payday. Bank mail from Gmail fills most of it in. You add the rest by hand, and you answer the questions Jarvis couldn't settle on its own.

## Where to find it

**Money** in the top nav, at `/money`. The conversation stays on the left on desktop, or behind the conversation bar on mobile. The page opens with a **Today** section: Available, a line for each loan and wallet, and your holdings. These are always as of today. Below it, the month section starts with the "Previous month" and "Next month" buttons; they change only the month (the tiles, Where it went and the feed), never Today. Money settings opens from the gear in the page header.

## What you can do

### Tell Jarvis what some payments were

You never tick rows. Say it in the conversation: "Saturday evening was a party at home", "the Swiggy ones yesterday were for dad", "make those Dining". Jarvis finds the payments by date and payee (payments have a date but no time of day, so "evening" means that date, and Jarvis says so), then changes all of them in one go. An occasion becomes a **Tag**, a kind of spending becomes the **Head**, and anything else (who or why) becomes the **Comment**. Changed rows read "Tagged just now" (or "Updated just now") until you reload. Jarvis replies with the rows and amounts, one **Undo** for the whole group, and **Not these**, which undoes it and asks which payments you meant.

When one day has five or more untagged payments, a card on the page asks "5 payments on Sat 12 Dec evening, one occasion?". **Name it** puts "5 payments · Sat 12 Dec evening" in the Jarvis box and opens the conversation. **Not together** hides the card for that day, with an Undo toast; it stays hidden after a reload.

### Connect Gmail and accounts

Connect Gmail from the empty state ("Connect Gmail to fill Money") or the Gmail chip in the header. Jarvis reads bank and card mail and turns it into entries. Open **Money settings** to add or edit accounts. The kinds are "Bank (money on hand)", "Credit card (dues)", "Investment platform", "Wallet (FASTag, Amazon Pay)" and "Loan (owed)". You can archive an account you no longer use. Statements for holdings, cards and loans arrive as Gmail attachments. When one is locked, Jarvis builds the password from what it already knows about you (name, date of birth, PAN, a card's last four digits, kept privately in What Jarvis knows) and asks in the notification bell for anything it is missing, so you don't type statement passwords into settings.

### Card names

Jarvis names a credit card from its bank's own mail, for example "HDFC Regalia Gold ••9649" or "Amazon Pay ICICI ••8003". It never replaces a name you chose. For a card whose mail never names it, the notification bell asks once, "What do you call HDFC Bank Credit Card ••6148?", and you answer right there. You can rename any card in Money settings, or tell the Assistant ("call ••6148 my Millennia card"), which offers an **Undo**.

### Log an expense

Tap **Add** to open "Add a transaction". Pick Expense, Refund, Income, Transfer, Investment or Family. For an expense you record two amounts:

- **Total paid** is what left your account.
- **My share** is your part when others will pay some back. It defaults to the total. Only My share counts in spending, Heads and trends.

When My share is less than the total, the row in the list shows "of ₹<total>" and the first line of its comment. When My share is 0, because you paid for someone else, the row shows the total paid in grey with no minus sign and "Not yours" before the comment, for example "Not yours · for dad". The card that opens from **Answer ›** shows the same amount, with "Not yours" or "of ₹<total>" but no comment.

Set the date, account and Head, and link the expense to a task if it belongs to one.

### Heads and One-off

A **Head** is an expense category such as Fuel, Groceries or Dining. Jarvis starts you with a default set and suggests one for each expense. Choose "New Head…" in the form to create your own. Renaming, reordering and archiving Heads aren't available on screen. Mark an expense **One-off** when it's irregular, like a car service, so the spending trends can show it separately from regular spending.

To teach Jarvis a payee, correct one of its expenses and say "always for this payee". There is no separate rules tool. The "Payee rules" list in Money settings shows what you've taught and lets you delete a rule.

### Bills and renewal prompts

A **Bill** is a charge you expect: one-off, every month or every year. Add one in Money settings with a name, amount and next due date. Bills due soon are set aside from Available. Jarvis also suggests Bills it spots, such as "Looks like Netflix ₹499/mo — track it?".

Turn on "Ask before it renews" for a Bill and Jarvis asks "Worth renewing?" ahead of the renewal. Yearly Bills ask once, a week before. Monthly Bills ask only when the value looks doubtful. You answer **Keep**, **Cancel**, **Not now** or **Don't raise again**. Cancel stops tracking the Bill; remember to cancel with the provider too.

### Available

Money opens with one line: "Until payday <date> ₹X → After salary ₹Y". **Until payday** is what you can spend from today to the next payday. Open the line to see one running sum: money in bank, less Bills due before payday (your declared Bills and your cards' bills in one list), planned task costs and your buffer, which gives Until payday; then plus your Salary, less the Bills due in the following window, which gives After salary. A salary that already landed a few days before payday is in money in bank, so it is shown ("landed <date> · already in Money in bank") and not added again. Card balances are never subtracted: a card's next bill is a Bill, counted once, and paying it from the bank lowers the number only by the bank's own drop. "Why this number" lists your bank accounts. You set the payday day and buffer in Money settings. Either number can be negative.

**Card bills.** A credit card's bill is a Bill on that card, counted in the window its due date falls in. Once the statement for its cycle is read, it is the statement's total due. Before the cycle closes, it is the card's spends minus refunds so far, shown as "so far · closes <date>". A closed cycle whose statement isn't read (locked, or not arrived yet) is billed for that cycle's spends minus refunds, and its due date is a guess that reads "about <date>". A bill shows as paid, and stops counting, once a payment covers it; with no payment seen by its due date it stops counting after that date. An archived card or one you haven't confirmed has no bill.

**Salary.** Jarvis learns your Salary from the bank balance notices: the rise around payday that no booked entry explains. It shows as the Salary line, "seen <date>" (or "you told me"). Tell the Assistant your salary to correct it; a later payday's rise replaces that. With no salary seen yet, After salary says it is waiting for your first payday.

### Needs a look

When Jarvis can't settle an entry, it asks you. Waiting items show on the Spent tile ("+ ₹X waiting on you") and under the "Needs a look" filter. Tap **Answer ›** to reply with one tap, such as a Head, "Always for {payee}", or "Not mine" for an unknown account. A "probably" figure estimates the waiting items that are likely real spending, but it is never added to Spent.

### Loans

A **loan account** is money you owe, such as a loan against shares, a home loan or a vehicle loan. Its balance is what you still **owe**. It is a debt, not money you have, so it never counts in **Available** or in **Spent**.

**How a loan appears.** When a bank or a lender Jarvis trusts emails you a loan report as a PDF, Jarvis reads it with AI. It then checks every figure against the report text. A figure the report doesn't state word for word is dropped, never guessed. The lender is taken from who really sent the mail, not from what the report says. The newest report wins and sets what you owe; an older one changes nothing.

**Locked PDFs.** Jarvis builds the password from what it knows about you and the loan number, using the formats lenders commonly use and, for a lender it doesn't know, a format it looks up once a week. If something it needs is missing, such as your date of birth, the notification bell asks for that one detail; only as a last resort does it ask for the password itself. Your answer opens the locked reports right away. Only you can see a detail you gave, by tapping **Show** on it in Settings › Memory, or on a "Jarvis tried" line in the bell.

**Payments count as moved, not spent.** A payment from your bank to the lender is money **moved** to the loan, not spending. It also lowers what you owe if it was made after the report's date. A small payment to the same lender that Jarvis can't tie to one loan stays as it was.

**The loan line.** Today shows one line for each loan: "Loan · <lender> · ₹X owed · cover N%". Tap the line to open the other figures, as of the report's date, when the report states them:

- **Can still draw**: how much more you can take.
- **Collateral**: the value of what you pledged.
- **Cover**: the limit as a percent of what you owe.
- **EMI**: your monthly instalment.
- **Next due**: when it is due.
- **Rate**: the interest rate.

Interest and charges due show only when they are above zero. A figure the report doesn't state is left out. If your cover is short, the line itself says "short by ₹X" in red (or "cover below 100%"), with no tap needed. Payments made since the report are taken off what you owe, and the shortfall is worked out again.

### Wallets

A **wallet** is any prepaid balance you spend from, such as a FASTag or your Amazon Pay balance. It is not money on hand and never counts in **Available**.

**Amazon Pay.** Amazon Pay's own "payment successful" emails are booked as spending from an Amazon Pay wallet, which Jarvis creates for you the first time one arrives. If your bank or card also reports the same payment (the same amount within a day), you still see one row: Jarvis merges the two when the charge names Amazon Pay or the same shop. When it can't tell, or the card isn't confirmed yet, it asks whether the newer one is a separate payment. A refund or cashback into your Amazon Pay balance goes back into the wallet. Jarvis reads your past Amazon Pay mail once.

**Top-ups are moved, not spent.** Adding money to your Amazon Pay balance from a bank or card is **Moved between yours**. The spending is counted when the wallet pays for something.

**Wallet lines.** Once you have a wallet, Today shows a line for it with its balance. A FASTag's balance comes from your bank's toll alerts, which print it after every toll. Until a balance is known, tap **Set balance** and type it; tap the balance later to correct it. After that, payments, refunds and top-ups move it for you. A quiet line says "Not part of Available".

### Investments and family

Today's "Holdings" line opens your holdings, grouped as shares, ETFs, mutual funds and bonds. They come from your latest statement and are "Not live prices." Money sent to or received from family appears on its own "Family" line and is never counted as spending or income.

## Ask Jarvis

- "How much can I spend before payday?"
- "Can I afford next month's bills once my salary lands?"
- "My salary is ₹2,47,000."
- "What did I spend on dining this month, and what is waiting on me?"
- "Log ₹450 for lunch at Blue Tokai, Dining."
- "Track Netflix as a monthly bill of ₹499, due on the 5th."
- "That Swiggy one is Dining, and always do that for Swiggy."
- "Set ₹8,000 as the planned cost of the flight-booking task."
- "How much do I owe on my loan, and is my pledge safe?"
- "How much is in my Amazon Pay, and what did I pay from it this month?"
- "Call ••6148 my Millennia card."

Money changes apply straight away with an "Undo" button. Deleting an expense from its drawer also shows an undo toast. See [trust and privacy](/start/trust-and-privacy/). Jarvis can rename a card or account for you, but it can't add Heads.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Expense**: one real payment, with total paid and My share.
- **Head**: an expense category.
- **One-off**: an irregular spend, flagged so trends can separate it.
- **Moved between yours**: transfers between your own accounts, never spending.
- **Wallet**: a prepaid balance you spend from, such as a FASTag or Amazon Pay. Never part of Available.
- **Owed**: what a loan account still costs you to clear. Never part of Available.
- **Money on hand**: the sum of your bank balances only.
- **Salary**: your monthly take-home pay, learned from the bank balance notices or told to the Assistant, which "after salary" adds on payday.
