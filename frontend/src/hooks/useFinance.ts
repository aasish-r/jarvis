/** Money (#327): React Query reads and writes over `/api/finance`. */
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  acceptReviewCandidate,
  createAccount,
  createBill,
  createHead,
  createTransaction,
  deleteBill,
  deleteTransaction,
  disconnectMail,
  fetchMailConnectUrl,
  fetchMailConnection,
  fetchOverview,
  fetchSettings,
  fetchTrends,
  getTaskBudget,
  listAccounts,
  listBills,
  listHeads,
  listReviewCandidates,
  listTransactions,
  ignoreReviewCandidate,
  putTaskBudget,
  restoreTransaction,
  updateAccount,
  updateBill,
  updateSettings,
  updateTransaction,
} from "../api/finance";
import { queryKeys } from "../lib/queryKeys";
import type {
  FinanceAccountCreate,
  FinanceAccountUpdate,
  FinanceBillCreate,
  FinanceBillUpdate,
  FinanceHeadCreate,
  FinanceReviewAcceptBody,
  FinanceSettingsUpdate,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionUpdate,
} from "../types/finance";

const QUERY_STALE_MS = 30_000;

function transactionKey(filters: FinanceTransactionFilters) {
  return queryKeys.finance.transactions({
    ...filters,
  } as Record<string, unknown>);
}

export function useFinanceOverview() {
  return useQuery({
    queryKey: queryKeys.finance.overview(),
    queryFn: () => fetchOverview(),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceTransactions(filters: FinanceTransactionFilters) {
  return useQuery({
    queryKey: transactionKey(filters),
    queryFn: () => listTransactions(filters),
    staleTime: QUERY_STALE_MS,
  });
}

/**
 * The review strip's dedicated read: review-flagged rows, not the page's
 * filtered expenses page. Keyed separately so a page filter never narrows the
 * strip; the page also filters direction/status client-side, so a backend that
 * has not yet shipped the `status` filter cannot make a transfer look like a
 * review item.
 */
export function useFinanceReviewTransactions() {
  return useQuery({
    queryKey: queryKeys.finance.reviewTransactions(),
    queryFn: () => listTransactions({ status: "needs_review", limit: 100 }),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceTrends(months = 6) {
  return useQuery({
    queryKey: queryKeys.finance.trends(months),
    queryFn: () => fetchTrends(months),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceAccounts() {
  return useQuery({
    queryKey: queryKeys.finance.accounts(),
    queryFn: () => listAccounts(),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceHeads() {
  return useQuery({
    queryKey: queryKeys.finance.heads(),
    queryFn: listHeads,
    staleTime: 5 * 60_000,
  });
}

export function useFinanceBills() {
  return useQuery({
    queryKey: queryKeys.finance.bills(),
    queryFn: () => listBills(true),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceSettings() {
  return useQuery({
    queryKey: queryKeys.finance.settings(),
    queryFn: fetchSettings,
    staleTime: 5 * 60_000,
  });
}

/** T4 consumes this; the client ships it now so the API seam is complete. */
export function useFinanceTaskBudget(taskId: string | null) {
  return useQuery({
    queryKey: queryKeys.finance.taskBudget(taskId ?? undefined),
    queryFn: () => getTaskBudget(taskId as string),
    enabled: Boolean(taskId),
  });
}

export function useCreateExpense() {
  return useMutation({
    mutationFn: (body: FinanceTransactionCreate) => createTransaction(body),
  });
}

export function useUpdateExpense() {
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: FinanceTransactionUpdate;
    }) => updateTransaction(id, body),
  });
}

export function useDeleteExpense() {
  return useMutation({
    mutationFn: (id: string) => deleteTransaction(id),
  });
}

export function useRestoreExpense() {
  return useMutation({
    mutationFn: (id: string) => restoreTransaction(id),
  });
}

export function useCreateAccount() {
  return useMutation({
    mutationFn: (body: FinanceAccountCreate) => createAccount(body),
  });
}

export function useUpdateAccount() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FinanceAccountUpdate }) =>
      updateAccount(id, body),
  });
}

export function useCreateBill() {
  return useMutation({
    mutationFn: (body: FinanceBillCreate) => createBill(body),
  });
}

export function useUpdateBill() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FinanceBillUpdate }) =>
      updateBill(id, body),
  });
}

export function useDeleteBill() {
  return useMutation({
    mutationFn: (id: string) => deleteBill(id),
  });
}

export function useCreateHead() {
  return useMutation({
    mutationFn: (body: FinanceHeadCreate) => createHead(body),
  });
}

export function useUpdateFinanceSettings() {
  return useMutation({
    mutationFn: (body: FinanceSettingsUpdate) => updateSettings(body),
  });
}

export function usePutTaskBudget() {
  return useMutation({
    mutationFn: ({
      taskId,
      plannedMinor,
    }: {
      taskId: string;
      plannedMinor: number | null;
    }) => putTaskBudget(taskId, { planned_minor: plannedMinor }),
  });
}

// --- Capture: review queue + Gmail connection (#330) --------------------------
// The capture reads live under the finance key family, so the backend's
// `finance` effect (declared by accept/ignore/connect/disconnect) reconciles
// them with the ledger without hand-written invalidation.

export function useFinanceReviewCandidates() {
  return useQuery({
    queryKey: queryKeys.finance.review(),
    queryFn: listReviewCandidates,
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceMailConnection() {
  return useQuery({
    queryKey: queryKeys.finance.mailConnection(),
    queryFn: fetchMailConnection,
    staleTime: QUERY_STALE_MS,
  });
}

export function useAcceptReviewCandidate() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FinanceReviewAcceptBody }) =>
      acceptReviewCandidate(id, body),
  });
}

export function useIgnoreReviewCandidate() {
  return useMutation({
    mutationFn: (id: string) => ignoreReviewCandidate(id),
  });
}

export function useStartMailConnect() {
  return useMutation({
    mutationFn: fetchMailConnectUrl,
  });
}

export function useDisconnectMail() {
  return useMutation({
    mutationFn: disconnectMail,
  });
}
