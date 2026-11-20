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

## 2. Split a bill with My share

If you paid for others, only your part should count as spending. Say so:

- "Dinner was 3,000, my share is 1,000."

Jarvis keeps the full amount paid and records 1,000 as **My share**. Spending, categories and trends count only My share. You can fix a row later: "Change my share on that dinner to 750."

## 3. Check the month

Ask:

- "How much can I spend before payday?"
- "What did I spend on dining this month?"

The Money page shows tiles for **Spent**, **Invested**, **Came in**, **Moved between yours** and **Family**. **Available** is the money in your bank, less card dues, bills due, planned task costs and your buffer. Open **Why this number** to see each part. Use the arrows beside the title to change month. **Where it went** breaks spending down by **Head** (your category, such as Dining or Fuel).

Paying back a loan is not spending. A payment from your bank to your lender is counted as **Moved between yours**, and it lowers what you owe. What you owe sits on the **Loan** card on Money and never changes **Available**. See [Loans](/modules/money/#loans).

## 4. Answer "Needs a look"

Sometimes Jarvis cannot settle a row, such as which Head a payment belongs to. Those rows wait for you. You see them in the bell, and on Money as a "+ waiting on you" button on the Spent tile, which opens **Needs a look**.

1. Choose **Answer ›** on a row. The question opens beside the conversation.
2. Tap a one-tap answer. For a repeat payee, choose **Always for** that payee so Jarvis learns the rule.
3. Or answer in conversation: "That Swiggy one is Dining, and always do that for Swiggy."

## 5. Set up a Bill

A **Bill** is an upcoming charge Jarvis can set aside from Available.

- "Track Netflix as a monthly bill of 499, due on the 5th."

Bills can be one-off, monthly or yearly. In **Money settings** (the gear on the Money page), the Bills section lets you edit, pause or resume one. Jarvis may also suggest a Bill it spotted in your spending. Turn on **Ask before it renews** to get a "Worth renewing?" question ahead of each renewal.

## Tips

- Link a task's planned cost to what you actually spend: "Set 8,000 as the planned cost of the flight-booking task."
- Deleting a transaction on the Money page shows an undo toast.
- Gmail and account setup live in **Money settings**, not in conversation.

For more, see the [Money](/modules/money/) page.
