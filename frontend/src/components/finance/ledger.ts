/** Feed shaping for the Money page (#350). Framework-free; the components draw. */

import { formatInr } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceTransaction,
  FinanceTransactionDirection,
  FinanceTransactionUpdate,
} from "../../types/finance";

export const DIRECTIONS: readonly FinanceTransactionDirection[] = [
  "expense",
  "refund",
  "income",
  "transfer",
  "investment",
];

export const DIRECTION_LABELS: Record<FinanceTransactionDirection, string> = {
  expense: "Expense",
  refund: "Refund",
  income: "Income",
  transfer: "Transfer",
  investment: "Investment",
};

/** "HDFC ••2210"; the name alone when the last four aren't known. */
export function accountLabel(
  account: Pick<FinanceAccount, "name" | "last4">,
): string {
  return account.last4 ? `${account.name} ••${account.last4}` : account.name;
}

export type AmountTone = "spend" | "credit" | "invested" | "moved";

/**
 * What the row's amount reads as. Spending shows My share with a minus; money
 * coming back or in shows a plus; investments and own-account moves carry no
 * sign — they are neither spending nor income.
 */
export function feedAmount(transaction: FinanceTransaction): {
  text: string;
  tone: AmountTone;
} {
  switch (transaction.direction) {
    case "expense":
      return {
        text: formatInr(-transaction.my_share_minor),
        tone: "spend",
      };
    case "refund":
      return {
        text: `+${formatInr(transaction.my_share_minor)}`,
        tone: "credit",
      };
    case "income":
      return {
        text: `+${formatInr(transaction.amount_minor)}`,
        tone: "credit",
      };
    case "investment":
      return { text: formatInr(transaction.amount_minor), tone: "invested" };
    default:
      return { text: formatInr(transaction.amount_minor), tone: "moved" };
  }
}

export interface FeedDay {
  date: string;
  rows: FinanceTransaction[];
}

/** Rows grouped by day, keeping the server's order (newest first). */
export function groupByDay(rows: readonly FinanceTransaction[]): FeedDay[] {
  const days: FeedDay[] = [];
  for (const row of rows) {
    const last = days[days.length - 1];
    if (last && last.date === row.occurred_on) last.rows.push(row);
    else days.push({ date: row.occurred_on, rows: [row] });
  }
  return days;
}

/**
 * The patch that puts back what a review answer changed: every key the answer
 * touched, restored from the row as it was, plus the review state.
 */
export function revertPatch(
  prior: FinanceTransaction,
  patch: FinanceTransactionUpdate,
): FinanceTransactionUpdate {
  const revert: Record<string, unknown> = {};
  for (const key of Object.keys(patch)) {
    if (key === "head") {
      revert.head_id = prior.head_id;
      continue;
    }
    revert[key] = (prior as unknown as Record<string, unknown>)[key] ?? null;
  }
  revert.status = prior.status;
  return revert as FinanceTransactionUpdate;
}

/** The full editable state of a row, for an Undo that restores all of it. */
export function transactionUpdateFrom(
  transaction: FinanceTransaction,
): FinanceTransactionUpdate {
  return {
    occurred_on: transaction.occurred_on,
    amount_minor: transaction.amount_minor,
    my_share_minor: transaction.my_share_minor,
    direction: transaction.direction,
    one_off: transaction.one_off,
    head_id: transaction.head_id,
    account_id: transaction.account_id,
    merchant: transaction.merchant,
    note: transaction.note,
    task_id: transaction.task_id,
    status: transaction.status,
    title: transaction.title,
    tags: transaction.tags ?? [],
    counterparty: transaction.counterparty,
    counter_account_id: transaction.counter_account_id,
    place: transaction.place,
  };
}

/** Who "always for this payee" is about, or null when the row names no one. */
export function payeeOf(transaction: FinanceTransaction): string | null {
  return (
    transaction.counterparty?.trim() || transaction.merchant?.trim() || null
  );
}
