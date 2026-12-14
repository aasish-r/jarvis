---
title: Track spending
description: Log expenses by saying them, check your month, clear questions and set up bills.
sidebar:
  order: 2
covers:
  - frontend/src/pages/Money.tsx
  - frontend/src/components/finance/**
  - frontend/src/viewComponents/FinanceOverviewView.tsx
  - frontend/src/viewComponents/FinanceReviewView.tsx
  - backend/app/domains/finance/**
  - backend/app/ai/capabilities/finance.py
---

Money in Jarvis counts only your own share of what you spend. If Gmail is connected, most bank and card mail fills the ledger for you. This guide covers the parts you do yourself.

## 1. Log an expense by saying it

Tell Jarvis what you spent.

- "Log 450 for lunch at Blue Tokai, Dining."
- "Spent 1,200 on groceries yesterday."

Jarvis records it and shows an **Undo** button. You can also use **Add** on the [Money](/modules/money/) page and choose Expense, Refund, Income, Transfer, Investment or Family.

## 2. Name a day's payments

Money has no bulk selection. To tag, head or comment many rows at once, tell Jarvis which day and what it was:

- "Saturday evening was a party."

Jarvis matches the payments by date, not time of day, and changes the matching rows together with one **Undo**. If it picked the wrong rows, choose **Not these**. Jarvis puts them back and asks which ones you meant.

When five or more untagged payments fall on one day, Money shows a **one occasion?** card for that day. **Name it** puts the day's reference into the conversation box, so you can say what it was. **Not together** hides the card for that day, with an **Undo**. Rows that Jarvis or the transaction drawer changed since the page loaded show "Tagged just now" or "Updated just now" until you reload.

## 3. Split a bill with My share

If you paid for others, only your part should count as spending. Say so:

- "Dinner was 3,000, my share is 1,000."

Jarvis keeps the full amount paid and records 1,000 as **My share**. Spending, categories and trends count only My share. You can fix a row later: "Change my share on that dinner to 750." On Money the row shows −₹1,000 with "of ₹3,000" under it.

### Paid for someone else

When you pay for something that isn't yours at all and the person will pay you back, say who it was for:

- "The train tickets today were for dad, he'll pay me back."

Jarvis sets My share to 0 and writes "for dad" in the row's comment, so it never counts as your spending. On Money the row shows what you paid, in grey with no minus sign, and "Not yours · for dad" under it.

- If it was a gift, say so ("dad's tickets are a gift"). A gift is your spending, under the **Gifts** Head.
- Money you send to a relative, and money they send back, is **Family**: "that UPI is dad paying me back". It never counts as spending or as income.
- If you forget who something was for, ask: "Who were the train tickets for?" or "What did I pay for dad this month?" Jarvis reads the comments to answer.

Jarvis doesn't keep a list of who owes you. The comment is the record.

## 4. Check the month

Ask:

- "How much can I spend before payday?"
- "What did I spend on dining this month?"

The Money page shows tiles for **Spent**, **Invested**, **Came in**, **Moved between yours** and **Family**. The page opens with a **Today** section. Its first line is "Until payday <date> ₹X → After salary ₹Y". **Until payday** (Available) is the money in your bank, less the Bills due before payday (your declared Bills and your cards' next bills, in one list), planned task costs and your buffer. **After salary** adds your Salary and sets aside the Bills due in the following window; until Jarvis has seen a salary it says it is waiting for your first payday. Open the line to see each part, or tell the Assistant your salary if it is off. Today also holds a line for each loan and wallet and your holdings. Below it, use the arrows at the head of the month section to change month; only the tiles, Where it went and the feed change. **Where it went** breaks spending down by **Head** (your category, such as Dining or Fuel).

Paying back a loan is not spending. A payment from your bank to your lender is counted as **Moved between yours**, and it lowers what you owe. What you owe is a **Loan** line in Today on Money (tap it for the rest) and never changes **Available**. See [Loans](/modules/money/#loans).

If you spend from a prepaid balance, such as a FASTag or your Amazon Pay balance, it has a wallet line in Today with its balance. A FASTag's balance comes from your bank's toll alerts, which print it after every toll. If Jarvis has not seen the balance yet, tap **Set balance** and type it; after that, payments and top-ups move it for you. A wallet is **not part of Available**. When Amazon Pay emails you a payment, Jarvis books it on your Amazon Pay wallet; if your bank or card also reports the same payment, you still see one row. Topping up your Amazon Pay balance from your bank is **Moved between yours**, not spending.

## 5. Answer "Needs a look"

Sometimes Jarvis cannot settle a row, such as which Head a payment belongs to. Those rows wait for you. You see them in the bell, and on Money as a "+ waiting on you" button on the Spent tile, which opens **Needs a look**.

1. Choose **Answer ›** on a row. The question opens in the Pane on the right.
2. Tap a one-tap answer. For a repeat payee, choose **Always for** that payee so Jarvis learns the rule.
3. Or answer in conversation: "That Swiggy one is Dining, and always do that for Swiggy."

## 6. Set up a Bill

A **Bill** is an upcoming charge Jarvis can set aside from Available. A credit card's next bill is a Bill too: Jarvis works it out for you (the statement's total due once read, otherwise the card's spends minus refunds for that cycle) and you never type it.

- "Track Netflix as a monthly bill of 499, due on the 5th."

Bills can be one-off, monthly or yearly. In **Money settings** (the gear on the Money page), the Bills section lets you edit, pause or resume one. Jarvis may also suggest a Bill it spotted in your spending. Turn on **Ask before it renews** to get a "Worth renewing?" question before it renews: a yearly Bill asks once each cycle, a monthly Bill only when its value looks doubtful, at most once a quarter.

## Tips

- Link a task's planned cost to what you actually spend: "Set 8,000 as the planned cost of the flight-booking task."
- Deleting a transaction on the Money page shows an undo toast.
- Gmail and account setup live in **Money settings**, not in conversation.

For more, see the [Money](/modules/money/) page.
