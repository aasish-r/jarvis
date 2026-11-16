/** Money (#327, #350): React Query reads and writes over `/api/finance`. */
import { useInfiniteQuery, useMutation, useQuery } from "@tanstack/react-query";
import {
  applyPayeeRule,
  createAccount,
  createBill,
  createHead,
  createRule,
  createTransaction,
  deleteBill,
  deleteRule,
  deleteTransaction,
  disconnectGmail,
  fetchGmailConnection,
  fetchMonth,
  fetchOverview,
  fetchSettings,
  fetchTrends,
  getGmailConnectUrl,
  getTaskBudget,
  listAccounts,
  listBills,
  listHeads,
  listRules,
  listTransactionEvidence,
  listTransactions,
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
  FinancePayeeRuleCreate,
  FinanceSettingsUpdate,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionUpdate,
} from "../types/finance";

const QUERY_STALE_MS = 30_000;

/** One feed page; the feed asks for the next page while a page comes back full. */
export const FEED_PAGE_SIZE = 50;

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
 * The Money feed: one day-grouped list, paged by offset. Keyed under the
 * transactions family so the `finance` effect reconciles every loaded page.
 */
export function useFinanceFeed(
  filters: Omit<FinanceTransactionFilters, "limit" | "offset">,
) {
  return useInfiniteQuery({
    queryKey: queryKeys.finance.feed({ ...filters } as Record<string, unknown>),
    queryFn: ({ pageParam }) =>
      listTransactions({
        ...filters,
        limit: FEED_PAGE_SIZE,
        offset: pageParam,
      }),
    initialPageParam: 0,
    getNextPageParam: (lastPage, pages) =>
      lastPage.transactions.length < FEED_PAGE_SIZE
        ? undefined
        : pages.reduce((sum, page) => sum + page.transactions.length, 0),
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceMonth(month: string) {
  return useQuery({
    queryKey: queryKeys.finance.month(month),
    queryFn: () => fetchMonth(month),
    staleTime: QUERY_STALE_MS,
  });
}

/** Evidence for one row; `data === null` means the read isn't shipped yet. */
export function useTransactionEvidence(transactionId: string | null) {
  return useQuery({
    queryKey: queryKeys.finance.evidence(transactionId ?? undefined),
    queryFn: () => listTransactionEvidence(transactionId as string),
    enabled: Boolean(transactionId),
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

/** Payee rules; `data === null` means the rules surface isn't shipped yet. */
export function usePayeeRules() {
  return useQuery({
    queryKey: queryKeys.finance.rules(),
    queryFn: listRules,
    staleTime: QUERY_STALE_MS,
  });
}

/** The Gmail connection; `data === null` means it isn't shipped yet. */
export function useGmailConnection() {
  return useQuery({
    queryKey: queryKeys.finance.gmail(),
    queryFn: fetchGmailConnection,
    staleTime: QUERY_STALE_MS,
    refetchOnWindowFocus: true,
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

export function useApplyPayeeRule() {
  return useMutation({
    mutationFn: (transactionId: string) => applyPayeeRule(transactionId),
  });
}

export function useCreateRule() {
  return useMutation({
    mutationFn: (body: FinancePayeeRuleCreate) => createRule(body),
  });
}

export function useDeleteRule() {
  return useMutation({
    mutationFn: (id: string) => deleteRule(id),
  });
}

export function useConnectGmail() {
  return useMutation({
    mutationFn: async () => {
      const url = await getGmailConnectUrl();
      window.location.href = url;
    },
  });
}

export function useDisconnectGmail() {
  return useMutation({
    mutationFn: () => disconnectGmail(),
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
