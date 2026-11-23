/** Money (#327, #350): the client half of the `/api/finance` surface. */
import type {
  FinanceAccount,
  FinanceAccountCreate,
  FinanceAccountUpdate,
  FinanceApplyRuleResponse,
  FinanceRuleField,
  FinanceBill,
  FinanceBillCreate,
  FinanceBillUpdate,
  FinanceSuggestedBill,
  FinanceValueLink,
  FinanceValueLinkSet,
  FinanceCasScope,
  FinanceCasState,
  FinanceEvidence,
  FinanceGmailConnection,
  FinanceHead,
  FinanceHoldings,
  FinanceLoans,
  FinanceWallets,
  FinanceMonth,
  FinanceOverview,
  FinancePayeeRule,
  FinancePayeeRuleCreate,
  FinanceSettings,
  FinanceSettingsUpdate,
  FinanceStatementIdentityUpdate,
  FinanceStatementState,
  FinanceTaskBudget,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTrends,
  FinanceTrendsFilters,
  FinanceTransactionList,
  FinanceTransactionUpdate,
} from "../types/finance";
import api from "./client";

function withDefined<T extends object>(value: T): T {
  return Object.fromEntries(
    Object.entries(value).filter(([, entry]) => entry !== undefined),
  ) as T;
}

// --- Available ----------------------------------------------------------------

export async function fetchOverview(asOf?: string): Promise<FinanceOverview> {
  const res = await api.get<FinanceOverview>("/finance/overview", {
    params: asOf ? { as_of: asOf } : undefined,
  });
  return res.data;
}

// --- Accounts -----------------------------------------------------------------

export async function listAccounts(
  includeArchived = false,
): Promise<FinanceAccount[]> {
  const res = await api.get<FinanceAccount[]>("/finance/accounts", {
    params: includeArchived ? { include_archived: true } : undefined,
  });
  return res.data;
}

export async function createAccount(
  body: FinanceAccountCreate,
): Promise<FinanceAccount> {
  const res = await api.post<FinanceAccount>("/finance/accounts", body);
  return res.data;
}

export async function updateAccount(
  id: string,
  body: FinanceAccountUpdate,
): Promise<FinanceAccount> {
  const res = await api.patch<FinanceAccount>(
    `/finance/accounts/${id}`,
    withDefined(body),
  );
  return res.data;
}

// --- Heads --------------------------------------------------------------------

export async function listHeads(): Promise<FinanceHead[]> {
  const res = await api.get<FinanceHead[]>("/finance/heads");
  return res.data;
}

// --- Expenses -----------------------------------------------------------------

export async function listTransactions(
  filters: FinanceTransactionFilters = {},
): Promise<FinanceTransactionList> {
  const { direction, ...rest } = filters;
  const res = await api.get<FinanceTransactionList>("/finance/transactions", {
    params: withDefined({
      ...rest,
      // Several directions travel as one comma list (`expense,refund`).
      direction: Array.isArray(direction) ? direction.join(",") : direction,
    }),
  });
  return res.data;
}

/** The monthly spending series over the feed's filter (`GET /finance/trends`). */
export async function getTrends(
  filters: FinanceTrendsFilters = {},
): Promise<FinanceTrends> {
  const { direction, ...rest } = filters;
  const res = await api.get<FinanceTrends>("/finance/trends", {
    params: withDefined({
      ...rest,
      direction: Array.isArray(direction) ? direction.join(",") : direction,
    }),
  });
  return res.data;
}

export async function createTransaction(
  body: FinanceTransactionCreate,
): Promise<FinanceTransaction> {
  const res = await api.post<FinanceTransaction>(
    "/finance/transactions",
    withDefined(body),
  );
  return res.data;
}

export async function updateTransaction(
  id: string,
  body: FinanceTransactionUpdate,
): Promise<FinanceTransaction> {
  const res = await api.patch<FinanceTransaction>(
    `/finance/transactions/${id}`,
    withDefined(body),
  );
  return res.data;
}

export async function deleteTransaction(id: string): Promise<void> {
  await api.delete(`/finance/transactions/${id}`);
}

export async function restoreTransaction(
  id: string,
): Promise<FinanceTransaction> {
  const res = await api.post<FinanceTransaction>(
    `/finance/transactions/${id}/restore`,
  );
  return res.data;
}

// --- Settings -----------------------------------------------------------------

export async function fetchSettings(): Promise<FinanceSettings> {
  const res = await api.get<FinanceSettings>("/finance/settings");
  return res.data;
}

export async function updateSettings(
  body: FinanceSettingsUpdate,
): Promise<FinanceSettings> {
  const res = await api.put<FinanceSettings>("/finance/settings", body);
  return res.data;
}

/** Store one scope's CAS PDF password (write-only); `null` clears it (#359). */
export async function putCasPassword(
  scope: FinanceCasScope,
  password: string | null,
): Promise<FinanceCasState> {
  const res = await api.put<FinanceCasState>("/finance/cas-password", {
    scope,
    password,
  });
  return res.data;
}

/** Save parts of the Statement identity (write-only); a `null` part clears it (#528). */
export async function putStatementIdentity(
  body: FinanceStatementIdentityUpdate,
): Promise<FinanceStatementState> {
  const res = await api.put<FinanceStatementState>(
    "/finance/statement-identity",
    body,
  );
  return res.data;
}

/** Store (or, with `null`, clear) one card's own statement password (#528). */
export async function putStatementPassword(
  accountId: string,
  password: string | null,
): Promise<FinanceStatementState> {
  const res = await api.put<FinanceStatementState>(
    "/finance/statement-password",
    { account_id: accountId, password },
  );
  return res.data;
}

// --- Holdings (#359) -----------------------------------------------------------

/** Holdings from the last CAS statements; null when the read isn't shipped. */
export function fetchHoldings(): Promise<FinanceHoldings | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinanceHoldings>("/finance/holdings");
    return res.data;
  });
}

// --- Loans (#541) --------------------------------------------------------------

/** Open loans and their newest lender report; null when the read isn't shipped. */
export function fetchLoans(): Promise<FinanceLoans | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinanceLoans>("/finance/loans");
    return res.data;
  });
}

// --- Wallets (#544) ------------------------------------------------------------

/** Live wallets with balance and this month's spend; null when the read isn't shipped. */
export function fetchWallets(): Promise<FinanceWallets | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinanceWallets>("/finance/wallets");
    return res.data;
  });
}

// --- Bills --------------------------------------------------------------------

export async function listBills(
  includeInactive = false,
): Promise<FinanceBill[]> {
  const res = await api.get<FinanceBill[]>("/finance/bills", {
    params: includeInactive ? { include_inactive: true } : undefined,
  });
  return res.data;
}

export async function listSuggestedBills(): Promise<FinanceSuggestedBill[]> {
  const res = await api.get<FinanceSuggestedBill[]>(
    "/finance/bills/suggestions",
  );
  return res.data;
}

export async function dismissSuggestedBill(payeeKey: string): Promise<void> {
  await api.put(
    `/finance/bills/suggestions/${encodeURIComponent(payeeKey)}/dismissal`,
  );
}

export async function undismissSuggestedBill(payeeKey: string): Promise<void> {
  await api.delete(
    `/finance/bills/suggestions/${encodeURIComponent(payeeKey)}/dismissal`,
  );
}

export async function createBill(
  body: FinanceBillCreate,
): Promise<FinanceBill> {
  const res = await api.post<FinanceBill>("/finance/bills", body);
  return res.data;
}

export async function updateBill(
  id: string,
  body: FinanceBillUpdate,
): Promise<FinanceBill> {
  const res = await api.patch<FinanceBill>(
    `/finance/bills/${id}`,
    withDefined(body),
  );
  return res.data;
}

export async function deleteBill(id: string): Promise<void> {
  await api.delete(`/finance/bills/${id}`);
}

// --- Value links (#520) ----------------------------------------------------

/** The Bill this Expense saved or earned with, or null. */
export async function getValueLink(
  transactionId: string,
): Promise<FinanceValueLink | null> {
  const res = await api.get<FinanceValueLink | null>(
    `/finance/transactions/${transactionId}/value-link`,
  );
  return res.data ?? null;
}

export async function putValueLink(
  transactionId: string,
  body: FinanceValueLinkSet,
): Promise<FinanceValueLink> {
  const res = await api.put<FinanceValueLink>(
    `/finance/transactions/${transactionId}/value-link`,
    body,
  );
  return res.data;
}

export async function deleteValueLink(transactionId: string): Promise<void> {
  await api.delete(`/finance/transactions/${transactionId}/value-link`);
}

// --- Task budgets (consumed by T4; API complete now) ---------------------------

export async function getTaskBudget(
  taskId: string,
): Promise<FinanceTaskBudget> {
  const res = await api.get<FinanceTaskBudget>(
    `/finance/tasks/${taskId}/budget`,
  );
  return res.data;
}

export async function putTaskBudget(
  taskId: string,
  body: { planned_minor: number | null; planned_head_id?: string | null },
): Promise<FinanceTaskBudget> {
  const res = await api.put<FinanceTaskBudget>(
    `/finance/tasks/${taskId}/budget`,
    body,
  );
  return res.data;
}

// --- Not-yet-shipped seams ----------------------------------------------------
// The email revamp (#350) lands endpoint by endpoint. A 404 from one of these
// means "not on this backend yet", which the page renders as an absent control,
// never as an error.

function isNotFound(error: unknown): boolean {
  return (error as { response?: { status?: number } }).response?.status === 404;
}

async function orNullOn404<T>(request: () => Promise<T>): Promise<T | null> {
  try {
    return await request();
  } catch (error) {
    if (isNotFound(error)) return null;
    throw error;
  }
}

// --- Month cash flow ----------------------------------------------------------

export async function fetchMonth(month?: string): Promise<FinanceMonth> {
  const res = await api.get<FinanceMonth>("/finance/month", {
    params: month ? { month } : undefined,
  });
  return res.data;
}

// --- Evidence -----------------------------------------------------------------

/** The source records behind a transaction; null when the read isn't shipped. */
export function listTransactionEvidence(
  id: string,
): Promise<FinanceEvidence[] | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinanceEvidence[]>(
      `/finance/transactions/${id}/evidence`,
    );
    return res.data;
  });
}

// --- Payee rules --------------------------------------------------------------

/** The owner's payee rules; null when the rules surface isn't shipped. */
export function listRules(): Promise<FinancePayeeRule[] | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinancePayeeRule[]>("/finance/rules");
    return res.data;
  });
}

export async function createRule(
  body: FinancePayeeRuleCreate,
): Promise<FinancePayeeRule> {
  const res = await api.post<FinancePayeeRule>(
    "/finance/rules",
    withDefined(body),
  );
  return res.data;
}

export async function deleteRule(id: string): Promise<void> {
  await api.delete(`/finance/rules/${id}`);
}

/**
 * "Always for this payee" (#357). `fields` are the corrected fields the rule
 * should learn; omitted, the server learns Head, type and tags. A 404 means the
 * row is gone, so it is an error like any other.
 */
export async function applyPayeeRule(
  transactionId: string,
  fields?: FinanceRuleField[],
): Promise<FinanceApplyRuleResponse> {
  const res = await api.post<FinanceApplyRuleResponse>(
    `/finance/transactions/${transactionId}/rule`,
    fields ? { fields } : undefined,
  );
  return res.data;
}

/**
 * Undo one "always for this payee" (#357): restores the rows the rule changed
 * and the rule itself. `false` when the token is gone (used, expired).
 */
export async function undoPayeeRule(undoToken: string): Promise<boolean> {
  const restored = await orNullOn404(async () => {
    await api.post(`/finance/rules/undo/${undoToken}`);
    return true;
  });
  return restored === true;
}

// --- Gmail connection (#353) --------------------------------------------------

/** The finance Gmail connection; null when the connection isn't shipped. */
export function fetchGmailConnection(): Promise<FinanceGmailConnection | null> {
  return orNullOn404(async () => {
    const res = await api.get<FinanceGmailConnection>(
      "/finance/gmail/connection",
    );
    return res.data;
  });
}

export async function getGmailConnectUrl(): Promise<string> {
  const res = await api.get<{ auth_url: string }>("/finance/gmail/connect");
  return res.data.auth_url;
}

export async function disconnectGmail(): Promise<void> {
  await api.delete("/finance/gmail/connection");
}
