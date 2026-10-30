/** Money (#327): the client half of the T1 `/api/finance` surface. */
import type {
  FinanceAcceptCandidateResponse,
  FinanceAccount,
  FinanceAccountCreate,
  FinanceAccountUpdate,
  FinanceBill,
  FinanceBillCreate,
  FinanceBillUpdate,
  FinanceHead,
  FinanceHeadCreate,
  FinanceMailConnect,
  FinanceMailConnection,
  FinanceOverview,
  FinanceReviewAcceptBody,
  FinanceReviewCandidate,
  FinanceSettings,
  FinanceSettingsUpdate,
  FinanceTaskBudget,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionList,
  FinanceTransactionUpdate,
  FinanceTrends,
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

export async function createHead(
  body: FinanceHeadCreate,
): Promise<FinanceHead> {
  const res = await api.post<FinanceHead>("/finance/heads", body);
  return res.data;
}

// --- Expenses -----------------------------------------------------------------

export async function listTransactions(
  filters: FinanceTransactionFilters = {},
): Promise<FinanceTransactionList> {
  const res = await api.get<FinanceTransactionList>("/finance/transactions", {
    params: withDefined(filters),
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

// --- Trends -------------------------------------------------------------------

export async function fetchTrends(months = 6): Promise<FinanceTrends> {
  const res = await api.get<FinanceTrends>("/finance/trends", {
    params: { months },
  });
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

// --- Bills --------------------------------------------------------------------

export async function listBills(
  includeInactive = false,
): Promise<FinanceBill[]> {
  const res = await api.get<FinanceBill[]>("/finance/bills", {
    params: includeInactive ? { include_inactive: true } : undefined,
  });
  return res.data;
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

// --- Capture: review queue + Gmail connection (#330) --------------------------

export async function listReviewCandidates(): Promise<
  FinanceReviewCandidate[]
> {
  const res = await api.get<FinanceReviewCandidate[]>("/finance/review");
  return res.data;
}

export async function acceptReviewCandidate(
  id: string,
  body: FinanceReviewAcceptBody = {},
): Promise<FinanceAcceptCandidateResponse> {
  const res = await api.post<FinanceAcceptCandidateResponse>(
    `/finance/review/${id}/accept`,
    withDefined(body),
  );
  return res.data;
}

export async function ignoreReviewCandidate(
  id: string,
): Promise<FinanceReviewCandidate> {
  const res = await api.post<FinanceReviewCandidate>(
    `/finance/review/${id}/ignore`,
  );
  return res.data;
}

export async function fetchMailConnection(): Promise<FinanceMailConnection> {
  const res = await api.get<FinanceMailConnection>("/finance/mail/connection");
  return res.data;
}

/** The consent URL for the separate finance Gmail grant; navigate full-page. */
export async function fetchMailConnectUrl(): Promise<FinanceMailConnect> {
  const res = await api.get<FinanceMailConnect>("/finance/mail/connect");
  return res.data;
}

export async function disconnectMail(): Promise<void> {
  await api.delete("/finance/mail/connection");
}
