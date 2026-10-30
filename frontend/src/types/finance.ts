/** Money (#327): wire types mirroring the T1 `/api/finance` schemas. */

export type FinanceAccountKind = "bank" | "credit_card";
export type FinanceTransactionDirection =
  | "expense"
  | "refund"
  | "income"
  | "transfer";
export type FinanceTransactionSource =
  | "manual"
  | "gmail"
  | "phone"
  | "sms"
  | "import";
export type FinanceTransactionStatus = "posted" | "needs_review";
export type FinanceBillRecurrence = "none" | "monthly";

export interface FinanceAccount {
  id: string;
  name: string;
  kind: FinanceAccountKind;
  institution: string | null;
  last4: string | null;
  balance_minor: number;
  currency: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface FinanceAccountCreate {
  name: string;
  kind: FinanceAccountKind;
  institution?: string | null;
  last4?: string | null;
  balance_minor: number;
  currency?: string;
}

export type FinanceAccountUpdate = Partial<
  Omit<FinanceAccountCreate, "balance_minor">
> & {
  balance_minor?: number;
  is_archived?: boolean;
};

export interface FinanceHead {
  id: string;
  name: string;
  sort_order: number;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface FinanceHeadCreate {
  name: string;
  sort_order?: number;
}

export interface FinanceTransaction {
  id: string;
  occurred_on: string;
  amount_minor: number;
  my_share_minor: number;
  currency: string;
  direction: FinanceTransactionDirection;
  one_off: boolean;
  head_id: string | null;
  head_name: string | null;
  account_id: string | null;
  account_name: string | null;
  merchant: string | null;
  note: string | null;
  task_id: string | null;
  source: FinanceTransactionSource;
  status: FinanceTransactionStatus;
  created_at: string;
  updated_at: string;
}

export interface FinanceTransactionCreate {
  occurred_on?: string;
  amount_minor: number;
  my_share_minor?: number | null;
  currency?: string;
  direction?: FinanceTransactionDirection;
  one_off?: boolean;
  head_id?: string | null;
  head?: string | null;
  account_id?: string | null;
  merchant?: string | null;
  note?: string | null;
  task_id?: string | null;
  source?: FinanceTransactionSource;
  status?: FinanceTransactionStatus;
  external_ref?: string | null;
}

/**
 * A transaction patch. Deliberately narrower than create: `source` and
 * `currency` are set at creation, not corrigible, and every field is explicit
 * so a create-only field cannot leak into the update contract.
 */
export interface FinanceTransactionUpdate {
  occurred_on?: string;
  amount_minor?: number;
  my_share_minor?: number | null;
  direction?: FinanceTransactionDirection;
  one_off?: boolean;
  head_id?: string | null;
  head?: string | null;
  account_id?: string | null;
  merchant?: string | null;
  note?: string | null;
  task_id?: string | null;
  status?: FinanceTransactionStatus;
  external_ref?: string | null;
}

export interface FinanceTransactionList {
  transactions: FinanceTransaction[];
  count: number;
  total_count?: number;
  total_minor: number;
}

export interface FinanceTransactionFilters {
  date_from?: string;
  date_to?: string;
  head_id?: string;
  account_id?: string;
  task_id?: string;
  one_off?: boolean;
  direction?: FinanceTransactionDirection;
  /** Backend filter (`?q=`); the wire name is short on purpose. */
  q?: string;
  /** Filter by review state; used by the dedicated review read. */
  status?: FinanceTransactionStatus;
  limit?: number;
  offset?: number;
}

export interface FinanceWindow {
  start: string;
  end: string;
}

export interface FinanceOverviewComponents {
  money_on_hand_minor: number;
  card_dues_minor: number;
  bills_due_minor: number;
  planned_task_costs_minor: number;
  buffer_minor: number;
}

export interface FinanceMonthSpend {
  month: string;
  total_minor: number;
  one_off_minor: number;
}

export interface FinancePlannedTask {
  task_id: string;
  title: string;
  planned_minor: number;
  due_on: string | null;
  head_id: string | null;
}

export interface FinanceBillDue {
  id: string;
  name: string;
  amount_minor: number;
  due_on: string;
  recurrence: FinanceBillRecurrence;
  is_active: boolean;
}

export interface FinanceOverview {
  available_minor: number;
  currency: string;
  window: FinanceWindow;
  components: FinanceOverviewComponents;
  accounts: FinanceAccount[];
  bills: FinanceBillDue[];
  planned_tasks: FinancePlannedTask[];
  month: FinanceMonthSpend;
}

export interface FinanceTrendMonth {
  month: string;
  total_minor: number;
  one_off_minor: number;
}

export interface FinanceTrendHead {
  head_id: string | null;
  name: string;
  total_minor: number;
  /**
   * The One-off part of this Head's current month (#328). Optional so a Pane
   * payload persisted before the split existed still renders (treated as 0).
   */
  one_off_minor?: number;
}

export interface FinanceTrends {
  total: FinanceTrendMonth[];
  by_head: FinanceTrendHead[];
  current_month_total_minor: number;
  current_month_one_off_minor: number;
}

export interface FinanceSettings {
  payday_day: number;
  buffer_minor: number;
  currency: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface FinanceSettingsUpdate {
  payday_day?: number;
  buffer_minor?: number;
  currency?: string;
}

export interface FinanceBill {
  id: string;
  name: string;
  amount_minor: number;
  due_on: string;
  next_due_on: string;
  recurrence: FinanceBillRecurrence;
  is_active: boolean;
  head_id: string | null;
  account_id: string | null;
  currency: string;
  created_at: string;
  updated_at: string;
}

export interface FinanceBillCreate {
  name: string;
  amount_minor: number;
  due_on: string;
  recurrence?: FinanceBillRecurrence;
  is_active?: boolean;
  head_id?: string | null;
  account_id?: string | null;
  currency?: string;
}

export type FinanceBillUpdate = Partial<FinanceBillCreate>;

export interface FinanceLinkedExpense {
  id: string;
  occurred_on: string;
  merchant: string | null;
  my_share_minor: number;
  direction: FinanceTransactionDirection;
}

export interface FinanceTaskBudget {
  task_id: string;
  planned_minor: number | null;
  actual_minor: number;
  variance_minor: number | null;
  planned_head_id: string | null;
  /** Backend-declared currency; amounts are always formatted with `formatInr`. */
  currency?: string;
  linked_expenses: FinanceLinkedExpense[];
}

// --- Capture: staged review candidates + the Gmail connection (#330) ---------
// Evidence-first capture (Gmail now, phone later) stages a candidate with its
// evidence header. The raw body never crosses this wire.

export type FinanceCaptureSource = "gmail" | "phone" | "sms";
export type FinanceReviewCandidateStatus = "staged" | "chosen" | "ignored";
export type FinanceMailConnectionStatus =
  | "disconnected"
  | "active"
  | "reauth_required"
  | "revoked";

export interface FinanceReviewCandidate {
  id: string;
  source: string;
  status: string;
  kind: string;
  amount_minor: number | null;
  direction: string | null;
  merchant: string | null;
  occurred_on: string | null;
  account_last4: string | null;
  reference_id: string | null;
  parser_version: string | null;
  suggested_head_id: string | null;
  suggested_head_name: string | null;
  sender: string | null;
  subject: string | null;
  received_at: string | null;
  note: string | null;
  created_at: string;
}

export interface FinanceReviewAcceptBody {
  head_id?: string | null;
  head?: string | null;
}

export interface FinanceAcceptCandidateResponse {
  candidate: FinanceReviewCandidate;
  transaction: FinanceTransaction | null;
}

export interface FinanceMailConnection {
  status: FinanceMailConnectionStatus | string;
  email: string | null;
  label: string;
  last_synced_at: string | null;
  last_error: string | null;
  setup_hint: string | null;
}

export interface FinanceMailConnect {
  auth_url: string;
}

/** True for a spending row the review strip may show.
 *
 * Only an explicit `needs_review` row counts: a headless transfer or income is
 * not a review item, and a posted expense with no Head is ordinary (it renders
 * as "Not sorted" in the expenses list, not as a review task).
 */
export function needsReview(transaction: FinanceTransaction): boolean {
  return (
    transaction.status === "needs_review" &&
    (transaction.direction === "expense" || transaction.direction === "refund")
  );
}
