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
---

Money is your personal ledger. It keeps your bank and card accounts, your expenses sorted by Head, the Bills you expect, and one **Available** number: how much you can spend before the next payday. Bank mail from Gmail fills most of it in. You add the rest by hand, and you answer the questions Jarvis couldn't settle on its own.

## Where to find it

**Money** in the top nav, at `/money`. The conversation stays on the left on desktop, or behind the conversation bar on mobile. Use the "Previous month" and "Next month" buttons beside the title to change month. Money settings opens from the gear in the page header.

## What you can do

### Connect Gmail and accounts

Connect Gmail from the empty state ("Connect Gmail to fill Money") or the Gmail chip in the header. Jarvis reads bank and card mail and turns it into entries. Open **Money settings** to add or edit accounts. The kinds are "Bank (money on hand)", "Credit card (dues)", "Investment platform" and "FASTag (tolls)". You can archive an account you no longer use. Statements for holdings and cards arrive as Gmail attachments; you give Jarvis the passwords and details once in Money settings, and they are write-only.

### Log an expense

Tap **Add** to open "Add a transaction". Pick Expense, Refund, Income, Transfer, Investment or Family. For an expense you record two amounts:

- **Total paid** is what left your account.
- **My share** is your part when others will pay some back. It defaults to the total. Only My share counts in spending, Heads and trends.

Set the date, account and Head, and link the expense to a task if it belongs to one.

### Heads and One-off

A **Head** is an expense category such as Fuel, Groceries or Dining. Jarvis starts you with a default set and suggests one for each expense. Choose "New Head…" in the form to create your own. Renaming, reordering and archiving Heads aren't available on screen. Mark an expense **One-off** when it's irregular, like a car service, so the spending trends can show it separately from regular spending.

To teach Jarvis a payee, correct one of its expenses and say "always for this payee". There is no separate rules tool. The "Payee rules" list in Money settings shows what you've taught and lets you delete a rule.

### Bills and renewal prompts

A **Bill** is a charge you expect: one-off, every month or every year. Add one in Money settings with a name, amount and next due date. Bills due soon are set aside from Available. Jarvis also suggests Bills it spots, such as "Looks like Netflix ₹499/mo — track it?".

Turn on "Ask before it renews" for a Bill and Jarvis asks "Worth renewing?" ahead of the renewal. Yearly Bills ask once, a week before. Monthly Bills ask only when the value looks doubtful. You answer **Keep**, **Cancel**, **Not now** or **Don't raise again**. Cancel stops tracking the Bill; remember to cancel with the provider too.

### Available

The Available line shows what you can spend from today to the next payday. Expand "Why this number" to see the parts: money in bank, card dues, Bills due, planned task costs and your buffer. You set the payday day and buffer in Money settings. Available can be negative.

### Needs a look

When Jarvis can't settle an entry, it asks you. Waiting items show on the Spent tile ("+ ₹X waiting on you") and under the "Needs a look" filter. Tap **Answer ›** to reply with one tap, such as a Head, "Always for {payee}", or "Not mine" for an unknown account. A "probably" figure estimates the waiting items that are likely real spending, but it is never added to Spent.

### Investments and family

The "Invested" tile links to your holdings, grouped as shares, ETFs, mutual funds and bonds. They come from your latest statement and are "Not live prices." Money sent to or received from family appears on its own "Family" line and is never counted as spending or income.

## Ask Jarvis

- "How much can I spend before payday?"
- "What did I spend on dining this month, and what is waiting on me?"
- "Log ₹450 for lunch at Blue Tokai, Dining."
- "Track Netflix as a monthly bill of ₹499, due on the 5th."
- "That Swiggy one is Dining, and always do that for Swiggy."
- "Set ₹8,000 as the planned cost of the flight-booking task."

Money changes apply straight away with an "Undo" button. Deleting an expense from its drawer also shows an undo toast. See [trust and privacy](/start/trust-and-privacy/). Jarvis can't add Heads or rename accounts for you.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Expense**: one real payment, with total paid and My share.
- **Head**: an expense category.
- **One-off**: an irregular spend, flagged so trends can separate it.
- **Moved between yours**: transfers between your own accounts, never spending.
- **Money on hand**: the sum of your bank balances only.
