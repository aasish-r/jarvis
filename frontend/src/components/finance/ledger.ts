/** Feed shaping for the Money page (#350). Framework-free; the components draw. */

import { formatCount, formatInr } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceFamilyFlow,
  FinanceGmailConnection,
  FinanceTransaction,
  FinanceTransactionDirection,
  FinanceTransactionUpdate,
} from "../../types/finance";

/** The list filter's value for "rows with no Head". */
export const NO_HEAD = "none";

export const DIRECTIONS: readonly FinanceTransactionDirection[] = [
  "expense",
  "refund",
  "income",
  "transfer",
  "investment",
  "family",
];

export const DIRECTION_LABELS: Record<FinanceTransactionDirection, string> = {
  expense: "Expense",
  refund: "Refund",
  income: "Income",
  transfer: "Transfer",
  investment: "Investment",
  family: "Family",
};

/**
 * The side a row keeps when it becomes Family: income and refunds came in,
 * everything else went out. A transfer does not say, so it is left to the
 * server (which reads the row's email); `null` means "let the server decide".
 */
export function familyFlowFrom(
  direction: FinanceTransactionDirection,
  flow?: FinanceFamilyFlow | null,
): FinanceFamilyFlow | null {
  if (direction === "family") return flow ?? null;
  if (direction === "transfer") return null;
  return direction === "income" || direction === "refund" ? "in" : "out";
}

/**
 * True when the name already carries the last four: a run of 3+ digits that
 * is the tail of `last4` ("••947" for 0947) or ends with it ("x0947").
 */
function nameCarriesLast4(name: string, last4: string): boolean {
  const runs = name.match(/\d{3,}/g) ?? [];
  return runs.some((run) => last4.endsWith(run) || run.endsWith(last4));
}

/**
 * "HDFC ••2210"; the name alone when the last four aren't known or the name
 * already says them (discovered accounts are often named "HDFC Bank ••2210").
 */
export function accountLabel(
  account: Pick<FinanceAccount, "name" | "last4">,
): string {
  const { name, last4 } = account;
  if (!last4 || nameCarriesLast4(name, last4)) return name;
  return `${name} ••${last4}`;
}

export type AmountTone =
  | "spend"
  | "unshared"
  | "credit"
  | "invested"
  | "moved"
  | "family";

/**
 * What the row's amount reads as. Spending shows My share with a minus; money
 * coming back or in shows a plus; investments and own-account moves carry no
 * sign — they are neither spending nor income. Family money is signed by the
 * way it went, in its own tone.
 */
export function feedAmount(transaction: FinanceTransaction): {
  text: string;
  tone: AmountTone;
} {
  switch (transaction.direction) {
    case "expense":
      // Paid for someone else: the total paid, unsigned and muted — never −₹0.
      if (transaction.my_share_minor === 0) {
        return {
          text: formatInr(transaction.amount_minor),
          tone: "unshared",
        };
      }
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
    case "family":
      // Signed by its side, but in its own tone: neither spending nor income.
      return transaction.flow === "in"
        ? { text: `+${formatInr(transaction.amount_minor)}`, tone: "family" }
        : { text: formatInr(-transaction.amount_minor), tone: "family" };
    default:
      return { text: formatInr(transaction.amount_minor), tone: "moved" };
  }
}

/**
 * What an expense says about its share beside the title: "Not yours" when
 * My share is 0, "of ₹<total>" when it is only part, then the first non-empty
 * line of the Comment. A full-share row (or any other direction) says nothing.
 */
export function shareParts(transaction: FinanceTransaction): string[] {
  if (transaction.direction !== "expense") return [];
  const { amount_minor: total, my_share_minor: mine } = transaction;
  if (mine >= total) return [];
  const parts = [mine === 0 ? "Not yours" : `of ${formatInr(total)}`];
  const comment = transaction.note
    ?.split(/\r?\n/)
    .map((line) => line.trim())
    .find(Boolean);
  if (comment) parts.push(comment);
  return parts;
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
 * Every loaded feed page as one list, each row once. Offset paging can repeat
 * a row when a new one lands between page reads; the first copy wins.
 */
export function flattenFeed(
  pages: readonly { transactions: FinanceTransaction[] }[],
): FinanceTransaction[] {
  const seen = new Set<string>();
  const rows: FinanceTransaction[] = [];
  for (const page of pages) {
    for (const row of page.transactions) {
      if (seen.has(row.id)) continue;
      seen.add(row.id);
      rows.push(row);
    }
  }
  return rows;
}

/**
 * The full state of a row as a patch, for an Undo that restores all of it —
 * the split, the tags, and an answered review's question and options. A
 * partial revert is lossy: the backend resets My share when the type changes.
 */
export function transactionUpdateFrom(
  transaction: FinanceTransaction,
): FinanceTransactionUpdate {
  return {
    occurred_on: transaction.occurred_on,
    amount_minor: transaction.amount_minor,
    my_share_minor: transaction.my_share_minor,
    direction: transaction.direction,
    ...(transaction.direction === "family" && transaction.flow
      ? { flow: transaction.flow }
      : {}),
    one_off: transaction.one_off,
    cashback: transaction.cashback,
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
    review_question: transaction.review_question,
    review_options: transaction.review_options ?? [],
  };
}

/** Who "always for this payee" is about, or null when the row names no one. */
export function payeeOf(transaction: FinanceTransaction): string | null {
  return (
    transaction.counterparty?.trim() || transaction.merchant?.trim() || null
  );
}

/**
 * "Reading 40 of 1,20,000" while Gmail is importing or mail is still waiting
 * to be read; `null` once everything is read (or on a backend without the
 * `extraction` field).
 */
export function gmailReadingLabel(
  connection: FinanceGmailConnection,
): string | null {
  const extraction = connection.extraction;
  if (!extraction) return null;
  const total = extraction.processed + extraction.pending;
  const busy =
    connection.backfill?.state === "running" || extraction.pending > 0;
  if (!busy || total <= 0) return null;
  return `Reading ${formatCount(extraction.processed)} of ${formatCount(total)}`;
}
