/**
 * The editable shape of one transaction, shared by the Add modal and the detail
 * drawer so both validate and serialise the same way. Framework-free.
 */

import { todayLocalIso } from "../../lib/dates";
import {
  minorToRupeeInput,
  parseRupeeInput,
  parseTagInput,
} from "../../lib/money";
import type {
  FinanceFamilyFlow,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionDirection,
} from "../../types/finance";

export const NEW_HEAD = "__new";

export interface TransactionDraft {
  direction: FinanceTransactionDirection;
  /** Family only: which way it went; `null` lets the server keep or derive it. */
  flow: FinanceFamilyFlow | null;
  paid: string;
  share: string;
  title: string;
  headId: string;
  newHead: string;
  merchant: string;
  accountId: string;
  date: string;
  tags: string;
  place: string;
  note: string;
  oneOff: boolean;
  cashback: boolean;
  taskId: string | null;
}

/** Spending rows carry a My share; the other types count in full. */
export function hasShare(direction: FinanceTransactionDirection): boolean {
  return direction === "expense" || direction === "refund";
}

export function draftFrom(
  transaction?: FinanceTransaction | null,
): TransactionDraft {
  return {
    direction: transaction?.direction ?? "expense",
    flow:
      transaction?.direction === "family" ? (transaction.flow ?? null) : null,
    paid: transaction ? minorToRupeeInput(transaction.amount_minor) : "",
    share:
      transaction && transaction.my_share_minor !== transaction.amount_minor
        ? minorToRupeeInput(transaction.my_share_minor)
        : "",
    title: transaction?.title ?? "",
    headId: transaction?.head_id ?? "",
    newHead: "",
    merchant: transaction?.merchant ?? "",
    accountId: transaction?.account_id ?? "",
    date: transaction?.occurred_on ?? todayLocalIso(),
    tags: (transaction?.tags ?? []).join(", "),
    place: transaction?.place ?? "",
    note: transaction?.note ?? "",
    oneOff: transaction?.one_off ?? false,
    cashback: transaction?.cashback ?? false,
    taskId: transaction?.task_id ?? null,
  };
}

export type DraftErrors = Partial<
  Record<"paid" | "share" | "date" | "head", string>
>;

/**
 * Validate a draft and build the wire payload. The same keys fit a create and
 * a patch; a patch always carries My share so a changed total never keeps a
 * stale split.
 */
export function payloadFrom(draft: TransactionDraft): {
  errors: DraftErrors;
  payload: FinanceTransactionCreate | null;
} {
  const errors: DraftErrors = {};
  const paidMinor = parseRupeeInput(draft.paid);
  const splits = hasShare(draft.direction);
  const shareMinor =
    splits && draft.share.trim() ? parseRupeeInput(draft.share) : null;
  if (paidMinor === null || paidMinor <= 0)
    errors.paid = "Enter the amount in rupees.";
  if (splits && draft.share.trim() && shareMinor === null)
    errors.share = "Enter My share in rupees.";
  if (shareMinor !== null && paidMinor !== null && shareMinor > paidMinor)
    errors.share = "My share can't be more than the total paid.";
  if (!draft.date) errors.date = "Pick a date.";
  if (draft.headId === NEW_HEAD && !draft.newHead.trim())
    errors.head = "Name the new Head.";
  if (Object.keys(errors).length > 0 || paidMinor === null) {
    return { errors, payload: null };
  }
  return {
    errors,
    payload: {
      amount_minor: paidMinor,
      my_share_minor: shareMinor ?? paidMinor,
      direction: draft.direction,
      ...(draft.direction === "family" && draft.flow
        ? { flow: draft.flow }
        : {}),
      occurred_on: draft.date,
      one_off: draft.oneOff,
      cashback: draft.direction === "refund" && draft.cashback,
      title: draft.title.trim() || null,
      merchant: draft.merchant.trim() || null,
      note: draft.note.trim() || null,
      place: draft.place.trim() || null,
      tags: parseTagInput(draft.tags),
      account_id: draft.accountId || null,
      head_id: draft.headId && draft.headId !== NEW_HEAD ? draft.headId : null,
      head: draft.headId === NEW_HEAD ? draft.newHead.trim() : null,
      task_id: draft.taskId,
    },
  };
}
