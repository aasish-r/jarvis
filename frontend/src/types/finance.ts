/** Money (#327, #350): wire types mirroring the `/api/finance` schemas. */

import type { PrivateField } from "./memories";

export type FinanceAccountKind =
  | "bank"
  | "credit_card"
  | "investment"
  | "wallet"
  | "loan";
export type FinanceTransactionDirection =
  | "expense"
  | "refund"
  | "income"
  | "transfer"
  | "investment"
  | "family";
/** Which way a family row's money went: `out` sent, `in` received. */
export type FinanceFamilyFlow = "out" | "in";
export type FinanceTransactionSource =
  | "manual"
  | "gmail"
  | "phone"
  | "sms"
  | "import";
export type FinanceTransactionStatus = "posted" | "needs_review";
export type FinanceBillRecurrence = "none" | "monthly" | "yearly";

export interface FinanceAccount {
  id: string;
  name: string;
  kind: FinanceAccountKind;
  institution: string | null;
  last4: string | null;
  balance_minor: number;
  currency: string;
  is_archived: boolean;
  /** True while Jarvis created it from evidence and the owner hasn't confirmed it. */
  discovered: boolean;
  balance_as_of: string | null;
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
  discovered?: boolean;
};

export interface FinanceHead {
  id: string;
  name: string;
  sort_order: number;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

/** What Jarvis remembered from a purchase comment; `id` is the Memory to forget. */
export interface FinanceRememberedValue {
  id: string;
  text: string;
}

export interface FinanceTransaction {
  id: string;
  occurred_on: string;
  amount_minor: number;
  my_share_minor: number;
  currency: string;
  direction: FinanceTransactionDirection;
  /** Set on family rows only (absent on older backends). */
  flow?: FinanceFamilyFlow | null;
  one_off: boolean;
  /** A refund proven to be card cashback, a reward redemption or a fee reversal. */
  cashback: boolean;
  head_id: string | null;
  head_name: string | null;
  account_id: string | null;
  account_name: string | null;
  merchant: string | null;
  note: string | null;
  task_id: string | null;
  source: FinanceTransactionSource;
  status: FinanceTransactionStatus;
  /** Human title ("Fuel at Sri Sita Rama Fuels"); see `transactionTitle`. */
  title: string | null;
  /** Normalised lower-kebab tags; `[]` when none. */
  tags: string[];
  /** Payee/payer, or the platform of an investment. */
  counterparty: string | null;
  /** The other own account of a transfer. */
  counter_account_id: string | null;
  place: string | null;
  /** The money value Jarvis kept from the comment (a `money` Memory), if any. */
  remembered?: FinanceRememberedValue | null;
  /** The one question an uncertain row asks (set while `needs_review`). */
  review_question: string | null;
  /** ≤ 3 one-tap answers; answering PATCHes `patch` + `status: "posted"`. */
  review_options: FinanceReviewOption[];
  /** True after any owner edit; automated passes never overwrite it. */
  user_edited: boolean;
  /** Waiting on a payee (type) question: an answer teaches the payee by default. */
  payee_question?: boolean;
  evidence_count: number;
  created_at: string;
  updated_at: string;
}

export interface FinanceReviewOption {
  label: string;
  patch: FinanceTransactionUpdate;
}

export interface FinanceTransactionCreate {
  occurred_on?: string;
  amount_minor: number;
  my_share_minor?: number | null;
  currency?: string;
  direction?: FinanceTransactionDirection;
  /** Family only; the backend defaults a new family row to sent. */
  flow?: FinanceFamilyFlow | null;
  one_off?: boolean;
  /** Refund only. */
  cashback?: boolean;
  head_id?: string | null;
  head?: string | null;
  account_id?: string | null;
  merchant?: string | null;
  note?: string | null;
  task_id?: string | null;
  source?: FinanceTransactionSource;
  status?: FinanceTransactionStatus;
  external_ref?: string | null;
  title?: string | null;
  tags?: string[];
  counterparty?: string | null;
  counter_account_id?: string | null;
  place?: string | null;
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
  /** Family only; omitted, a row becoming family keeps the side of its type. */
  flow?: FinanceFamilyFlow | null;
  one_off?: boolean;
  /** Refund only; retyping the row away clears it. */
  cashback?: boolean;
  head_id?: string | null;
  head?: string | null;
  account_id?: string | null;
  merchant?: string | null;
  note?: string | null;
  task_id?: string | null;
  status?: FinanceTransactionStatus;
  external_ref?: string | null;
  title?: string | null;
  tags?: string[];
  counterparty?: string | null;
  counter_account_id?: string | null;
  place?: string | null;
  /** Restored by the undo of a one-tap review answer. */
  review_question?: string | null;
  review_options?: FinanceReviewOption[];
  /**
   * Answers "Is HDFC Bank ••2210 yours?": `mine` confirms the account and
   * posts its waiting rows. An account that isn't the owner's is archived in
   * Money settings, which takes its captured rows out of the totals.
   */
  account_answer?: "mine";
  /**
   * Answers "₹X to Y again on 10 Nov — a separate payment?": `same` removes
   * the row as a repeat (restorable).
   */
  duplicate_answer?: "same";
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
  /** A Head id, or `"none"` for rows with no Head. */
  head_id?: string;
  account_id?: string;
  task_id?: string;
  one_off?: boolean;
  /** One direction, or several (sent comma-separated, e.g. `expense,refund`). */
  direction?: FinanceTransactionDirection | FinanceTransactionDirection[];
  /** Backend filter (`?q=`); the wire name is short on purpose. */
  q?: string;
  /** Filter by review state. */
  status?: FinanceTransactionStatus;
  /** Exact tag match. */
  tag?: string;
  /** Alias of `status=needs_review`. */
  needs_review?: boolean;
  /** `YYYY-MM`; sugar for the month's date_from/date_to. */
  month?: string;
  limit?: number;
  offset?: number;
}

export interface FinanceWindow {
  start: string;
  end: string;
}

export interface FinanceOverviewComponents {
  money_on_hand_minor: number;
  /** Card bills due before payday (#558): the unpaid `kind: "card"` rows of `bills`. */
  card_dues_minor: number;
  /** Declared Bills due before payday. */
  bills_due_minor: number;
  planned_task_costs_minor: number;
  buffer_minor: number;
}

export interface FinanceMonthSpend {
  month: string;
  total_minor: number;
  one_off_minor: number;
  /** Labelled estimate of waiting rows (#526); never part of `total_minor`. */
  probably_spending_minor?: number;
  probably_spending_count?: number;
}

export interface FinancePlannedTask {
  task_id: string;
  title: string;
  planned_minor: number;
  due_on: string | null;
  head_id: string | null;
}

/**
 * One row of a window's Bills due: a declared Bill or a card bill (#558).
 * A card bill is derived (`id` is `card:<account_id>:<due_on>`). `state`:
 * `due` (declared, or a read statement's total due), `running` (spends since the
 * last close, still rising until `closes_on`) or `paid` (shown, never counted).
 * `due_approx` marks a due date guessed from mail dates. The #558 fields are
 * optional so an older persisted Pane payload still renders.
 */
export interface FinanceBillDue {
  id: string;
  name: string;
  amount_minor: number;
  due_on: string;
  recurrence: FinanceBillRecurrence;
  is_active: boolean;
  kind?: "bill" | "card";
  account_id?: string | null;
  state?: "due" | "running" | "paid";
  closes_on?: string | null;
  due_approx?: boolean;
  paid_on?: string | null;
}

/**
 * Available's second answer (#558): Available + salary − the Bills due in the
 * payday → following payday window. `available_minor` is null until a salary is
 * known; `salary_stated` is true when the owner told the Assistant.
 */
export interface FinanceAfterSalary {
  window: FinanceWindow;
  salary_minor: number | null;
  salary_seen_on: string | null;
  salary_stated: boolean;
  /** This payday's salary already landed: it is in Money in bank, shown but not added. */
  salary_landed?: boolean;
  bills: FinanceBillDue[];
  bills_due_minor: number;
  available_minor: number | null;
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
  /** Optional so an older persisted Pane payload still renders. */
  after_salary?: FinanceAfterSalary | null;
}

export interface FinanceTrendMonth {
  month: string;
  total_minor: number;
  one_off_minor: number;
  /**
   * The monthly / yearly payees' part of `total_minor` (#517); Everyday is what
   * is left once this and `one_off_minor` are taken out. Optional so a Pane
   * payload persisted before the split renders as all Everyday.
   */
  recurring_minor?: number;
  /** `total - one_off - recurring`, as the backend states it; the UI derives it. */
  everyday_minor?: number;
  /** Labelled estimate of waiting rows (#526); never part of `total_minor`. */
  probably_spending_minor?: number;
  probably_spending_count?: number;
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
  /** The Recurring part of this Head's current month (#517). */
  recurring_minor?: number;
}

/** The feed's filter, plus the window, for `GET /finance/trends` (#516). */
export interface FinanceTrendsFilters {
  /** 1–24; the backend default is 6. */
  months?: number;
  /** A Head id, or `"none"` for rows with no Head. */
  head_id?: string;
  account_id?: string;
  one_off?: boolean;
  /** One direction, or several (sent comma-separated, e.g. `expense,refund`). */
  direction?: FinanceTransactionDirection | FinanceTransactionDirection[];
  tag?: string;
  /** Text search (`?q=`). */
  q?: string;
}

export interface FinanceTrends {
  total: FinanceTrendMonth[];
  by_head: FinanceTrendHead[];
  current_month_total_minor: number;
  current_month_one_off_minor: number;
  current_month_recurring_minor?: number;
  current_month_probably_spending_minor?: number;
  current_month_probably_spending_count?: number;
}

export interface FinanceSettings {
  payday_day: number;
  buffer_minor: number;
  currency: string;
  /** The owner's override; null means inferred from spending (#361). */
  home_city?: string | null;
  /** What spending says, shown as the field's placeholder (#361). */
  inferred_home_city?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export type FinanceHoldingKind =
  | "equity"
  | "etf"
  | "mutual_fund"
  | "bond"
  | "other";

export type FinanceCasKind = "nsdl" | "cdsl" | "cams" | "kfintech";

/** One instrument held, as the last CAS statement values it (never live). */
export interface FinanceHolding {
  id: string;
  name: string;
  isin: string;
  kind: FinanceHoldingKind;
  /** Decimal string as stated ("102.702"). */
  units: string;
  value_minor: number;
  as_of: string;
  source_kind: FinanceCasKind;
}

export interface FinanceHoldings {
  as_of: string | null;
  total_value_minor: number;
  sources: { kind: FinanceCasKind; as_of: string }[];
  holdings: FinanceHolding[];
}

/** A figure the lender's report states beyond the named fields, as shown there. */
export interface FinanceLoanFact {
  label: string;
  value: string;
}

/** What kind of loan a report describes (#541). */
export type FinanceLoanKind =
  | "securities"
  | "home"
  | "personal"
  | "vehicle"
  | "education"
  | "gold"
  | "business"
  | "credit_line"
  | "other";

/** One loan account (#541) and the figures of the lender's newest report. */
export interface FinanceLoan {
  account_id: string;
  name: string;
  institution: string | null;
  /** The lender's loan account number ("234760"). */
  account_ref: string | null;
  sanction_minor: number | null;
  /** What is owed: the report's "Loan Amount", lowered by payments since. */
  outstanding_minor: number;
  outstanding_interest_minor: number | null;
  outstanding_charges_minor: number | null;
  drawing_power_minor: number | null;
  available_for_disbursement_minor: number | null;
  shortfall_minor: number | null;
  /** Stated coverage percent, a decimal string ("132.40"). */
  dp_to_loan_percent: string | null;
  /** The collateral's stated value; null for an unsecured loan. */
  pledged_value_minor: number | null;
  /** The lender name the report states; `institution` is the trusted signer. */
  lender_name?: string | null;
  loan_kind?: FinanceLoanKind | null;
  emi_minor?: number | null;
  next_due_on?: string | null;
  /** Decimal string as the report states it ("10.50"). */
  interest_rate_percent?: string | null;
  /** Other grounded figures the report states. */
  facts?: FinanceLoanFact[];
  /** The report's "as on" date; null before any report. */
  as_of: string | null;
  /** True when the report shows a shortfall or DP-to-loan below 100. */
  low_coverage: boolean;
  note: string | null;
}

/** Every open loan; never part of Available. */
export interface FinanceLoans {
  loans: FinanceLoan[];
  total_outstanding_minor: number;
}

/**
 * One live wallet (#544): a FASTag, the Amazon Pay balance… `balance_minor` is
 * null until the owner states a balance; after that it is the stated balance
 * moved by every later row on the wallet.
 */
export interface FinanceWallet {
  account_id: string;
  name: string;
  institution: string | null;
  last4: string | null;
  balance_minor: number | null;
  balance_as_of: string | null;
  /** Net My share spent from it in the current month (refunds lower it). */
  spent_this_month_minor: number;
  discovered: boolean;
}

/** Every live wallet; never part of Available. */
export interface FinanceWallets {
  wallets: FinanceWallet[];
  /** Sum of the known balances; null when no wallet has one yet. */
  total_balance_minor: number | null;
  spent_this_month_minor: number;
}

export interface FinanceSettingsUpdate {
  payday_day?: number;
  buffer_minor?: number;
  currency?: string;
  /** "" clears the override. */
  home_city?: string;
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
  /** The payee its paying Expenses carry; they attach automatically. */
  payee_match_key: string | null;
  /** Date of the latest Expense attached to the current cycle, if any. */
  paid_on: string | null;
  /** What it gives back: a derived saving on matching Expenses (#520). */
  benefit_rule: FinanceBenefitRule | null;
  /** This cycle's value ledger; null until it paid or gave anything back. */
  value: FinanceBillValue | null;
  /** `on`: ask "Worth renewing?" before it renews; `never`: do not (#521). */
  renewal_prompt: FinanceRenewalPrompt;
  created_at: string;
  updated_at: string;
}

/** "N% off at a payee" (#520). `payee` (words) is accepted on write. */
export interface FinanceBenefitRule {
  kind: "percent_off";
  /** A fraction: 0.1 is 10% off. */
  rate: number;
  payee_match_key?: string;
  payee?: string;
}

export interface FinanceBillValue {
  paid_minor: number;
  saved_minor: number;
  earned_minor: number;
  got_back_minor: number;
  net_minor: number;
  last_used_on: string | null;
}

export type FinanceValueKind = "saved" | "earned";

/** One Expense's manual "saved / earned with this Bill" link (#520). */
export interface FinanceValueLink {
  id: string;
  bill_id: string;
  bill_name: string;
  transaction_id: string | null;
  kind: FinanceValueKind;
  amount_minor: number;
  occurred_on: string;
  note: string | null;
}

export interface FinanceValueLinkSet {
  bill_id: string;
  kind: FinanceValueKind;
  amount_minor: number;
  note?: string | null;
}

export type FinanceRenewalPrompt = "on" | "never";

export interface FinanceBillCreate {
  name: string;
  amount_minor: number;
  due_on: string;
  recurrence?: FinanceBillRecurrence;
  is_active?: boolean;
  head_id?: string | null;
  account_id?: string | null;
  currency?: string;
  payee_match_key?: string | null;
  /** null or {} clears it. */
  benefit_rule?: FinanceBenefitRule | Record<string, never> | null;
  renewal_prompt?: FinanceRenewalPrompt;
}

/** A payee the recurring detector finds that no Bill tracks yet. */
export interface FinanceSuggestedBill {
  payee_match_key: string;
  name: string;
  cadence: "monthly" | "yearly" | "likely_yearly";
  recurrence: FinanceBillRecurrence;
  amount_minor: number;
  due_on: string;
  last_charged_on: string;
  head_id: string | null;
  /** A card's annual fee read from its statement: the Bill is on this card (#528). */
  account_id?: string | null;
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

// --- Month cash flow (#350) --------------------------------------------------

export interface FinanceMonthHead {
  head_id: string | null;
  name: string;
  spent_minor: number;
}

export interface FinanceMonthPlatform {
  platform: string;
  amount_minor: number;
}

export interface FinanceMonthTag {
  tag: string;
  spent_minor: number;
  first_on: string;
  last_on: string;
}

/** `GET /finance/month`: one month's cash flow, split the way the owner reads it. */
export interface FinanceMonth {
  month: string;
  currency: string;
  /** Expense My share minus refunds. */
  spent_minor: number;
  invested_minor: number;
  income_minor: number;
  moved_minor: number;
  /** Sent to family; never Spent. Absent on older backends. */
  family_sent_minor?: number;
  /** Received from family; never Came in. */
  family_received_minor?: number;
  needs_review_count: number;
  /** Waiting on the owner; not included in any of the totals above. */
  needs_review_minor: number;
  /**
   * Waiting rows that are most likely real spending (#526): an estimate shown
   * beside Spent, never inside it. Absent on older backends.
   */
  probably_spending_minor?: number;
  probably_spending_count?: number;
  by_head: FinanceMonthHead[];
  invested_by_platform: FinanceMonthPlatform[];
  top_tags: FinanceMonthTag[];
}

// --- Evidence (#350): the source records behind a transaction, no bodies ------

export interface FinanceEvidence {
  id: string;
  source: string;
  kind:
    | "bank_alert"
    | "card_alert"
    | "merchant_receipt"
    | "investment"
    | "statement"
    | "other";
  sender: string | null;
  subject: string | null;
  received_at: string | null;
  summary: string | null;
  /** Opens this exact email in Gmail; null when there is no link to give. */
  url: string | null;
}

// --- Money questions in the Conversation (`finance.review`) ---------------------

/**
 * The `finance.review` Pane payload: one Money question (a bell item or a
 * "Needs a look" row) with the row it is about and the email behind it.
 * Rendered from the live ledger by the backend on every open and answer.
 */
export interface FinanceReviewPayload extends Record<string, unknown> {
  transaction: FinanceTransaction;
  account: {
    id: string;
    name: string;
    institution: string | null;
    last4: string | null;
    kind: FinanceAccountKind;
    discovered: boolean;
    is_archived: boolean;
  } | null;
  question: string | null;
  /** The answers to tap while the row still waits; `[]` once answered. */
  options: FinanceReviewOption[];
  /** The question's identity: the account for an account question, else the row. */
  ref: { type: "account" | "row"; id: string } | null;
  asks_account: boolean;
  /** Rows this question's answer settles (an account's rows, or a payee group's). */
  waiting_count: number;
  evidence: FinanceEvidence[];
  answered: boolean;
  /** Removed with an account that was not the owner's. */
  removed: boolean;
  /** Money questions still open, including this one while it waits. */
  open_count: number;
  /** A row question with a payee: the answer can also teach that payee's rule. */
  can_teach_payee: boolean;
  /** Other rows of this payee group: an answer covers them unless switched off. */
  payee_waiting_count: number;
}

// --- Renewal prompts in the Conversation (`finance.renewal`) --------------------

export type FinanceRenewalAnswer = "keep" | "cancel" | "not_now" | "never";

/**
 * The `finance.renewal` Pane payload: one Bill about to renew ("Worth renewing?")
 * with its value ledger and payments. Rendered from the live ledger by the
 * backend on every open and answer.
 */
export interface FinanceRenewalPayload extends Record<string, unknown> {
  bill: {
    id: string;
    name: string;
    amount_minor: number;
    recurrence: FinanceBillRecurrence;
    is_active: boolean;
    renewal_prompt: FinanceRenewalPrompt;
    account_id: string | null;
  };
  /** The day the Bill renews on; with the Bill, the prompt's key. */
  cycle: string;
  days_until: number;
  value: FinanceBillValue | null;
  payments: { id: string; occurred_on: string; amount_minor: number }[];
  /** The answers to tap while the prompt is open; `[]` once answered. */
  options: { answer: FinanceRenewalAnswer; label: string }[];
  answered: boolean;
  answer: FinanceRenewalAnswer | null;
}

// --- Payee rules (#350) -------------------------------------------------------

export interface FinancePayeeRule {
  id: string;
  match_key: string;
  label: string;
  head_id: string | null;
  direction: FinanceTransactionDirection | null;
  tags: string[] | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface FinancePayeeRuleCreate {
  match_key: string;
  label: string;
  head_id?: string | null;
  direction?: FinanceTransactionDirection | null;
  tags?: string[] | null;
  title?: string | null;
}

/** `POST /finance/transactions/{id}/rule` — "always for this payee" (#357). */
export type FinanceRuleField = "head_id" | "direction" | "tags" | "title";

export interface FinanceApplyRuleResponse {
  rule: FinancePayeeRule;
  applied_count: number;
  undo_token: string | null;
}

// --- Gmail connection (#353) --------------------------------------------------

export type FinanceGmailStatus = "disconnected" | "active" | "reauth_required";

export interface FinanceGmailConnection {
  status: FinanceGmailStatus;
  email: string | null;
  last_synced_at: string | null;
  backfill: {
    state: "idle" | "running" | "done";
    imported: number;
    window_start: string | null;
  };
  /** Mail waiting to be read vs read; absent on an older backend. */
  extraction?: { pending: number; processed: number };
}

// ---- Statement unlock (#543) ----
// Mirrors backend/app/domains/finance/capture/unlock_contract.py. No shape here
// ever holds a private-fact value or a password, except the two request bodies.

export const STATEMENT_UNLOCK_TYPE = "statement_unlock";

export type StatementKind = "card" | "loan" | "cas";
export type CasUnlockScope = "cas:depository" | "cas:rta";
/** A fact the bell may ask for: every private field but the statement password. */
export type UnlockFactField = Exclude<PrivateField, "statement_password">;

/** One format Jarvis built and tried, for the bell's explanation. */
export interface TriedFormat {
  format_id: string;
  /** Plain English, e.g. "first 4 letters of your name + day and month of birth". */
  label: string;
  source_url: string | null;
  /** The private fields the recipe used, named only. */
  fields_used: PrivateField[];
}

export interface WaitingOnFact {
  need: "fact";
  field: UnlockFactField;
  scope: string | null;
}

export interface WaitingOnPassword {
  need: "password";
  account_id: string | null;
  cas_scope: CasUnlockScope | null;
  tried: TriedFormat[];
}

export type WaitingOn = WaitingOnFact | WaitingOnPassword;

/** One statement a bell item stands for, named for the owner. */
export interface WaitingStatement {
  kind: StatementKind;
  statement_id: string;
  account_id: string | null;
  name: string;
}

/** `parsed_data` of a `need: fact` item: one per missing `field:scope`. */
export interface StatementUnlockFactData {
  need: "fact";
  key: string;
  field: UnlockFactField;
  scope: string | null;
  label: string;
  statements: WaitingStatement[];
  still_locked: boolean;
  resolved_by: string | null;
}

/** `parsed_data` of a `need: password` item: one per locked account or CAS scope. */
export interface StatementUnlockPasswordData {
  need: "password";
  key: string;
  account_id: string | null;
  cas_scope: CasUnlockScope | null;
  kind: StatementKind;
  account_name: string;
  /** Display only. */
  issuer: string;
  /** The account's institution ("HDFC Bank"): the scope a customer ID is saved under. */
  institution?: string | null;
  status: "needs_password" | "wrong_password";
  tried: TriedFormat[];
  statements: WaitingStatement[];
  resolved_by: string | null;
}

export type StatementUnlockData =
  | StatementUnlockFactData
  | StatementUnlockPasswordData;

/** `POST /api/finance/unlock/fact` */
export interface UnlockFactRequest {
  field: UnlockFactField;
  scope?: string | null;
  value: string;
}

export interface UnlockFactResponse {
  opened: number;
  still_waiting: number;
}

/** `POST /api/finance/unlock/password`: exactly one of `account_id` and `cas_scope`. */
export type UnlockPasswordRequest =
  | { account_id: string; cas_scope?: never; password: string }
  | { cas_scope: CasUnlockScope; account_id?: never; password: string };

/**
 * `POST /api/finance/unlock/reveal` (#547): the password one tried format builds
 * from the owner's current facts. Exactly one of `account_id` and `cas_scope`.
 */
export type TriedRevealRequest =
  | { account_id: string; cas_scope?: never; format_id: string }
  | { cas_scope: CasUnlockScope; account_id?: never; format_id: string };

/** `value` is null exactly when `missing` names the facts it can't be built without. */
export interface TriedRevealResponse {
  value: string | null;
  missing: PrivateField[];
}

export interface UnlockPasswordResponse {
  opened: number;
  learned_format: { label: string } | null;
  /** `memory_id` is the replaced row; restoring it is the Undo. */
  corrected_fact: {
    memory_id: string;
    field: UnlockFactField;
    label: string;
  } | null;
}

/** A day with five or more untagged payments: Money's "one occasion?" card (#574). */
export interface FinanceOccasion {
  day: string;
  count: number;
  total_minor: number;
  /** "5 payments on Sat 12 Dec evening, one occasion?" */
  question: string;
  /** What "Name it" puts in the Jarvis box: "5 payments · Sat 12 Dec evening". */
  reference: string;
}
