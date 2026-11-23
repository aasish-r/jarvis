/** Money (#327, #350): React Query reads and writes over `/api/finance`. */
import { useEffect, useRef } from "react";
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  applyPayeeRule,
  undoPayeeRule,
  createAccount,
  createBill,
  createRule,
  createTransaction,
  deleteBill,
  deleteValueLink,
  getValueLink,
  putValueLink,
  deleteRule,
  deleteTransaction,
  disconnectGmail,
  fetchGmailConnection,
  fetchHoldings,
  fetchLoans,
  fetchMonth,
  fetchWallets,
  fetchOverview,
  fetchSettings,
  getGmailConnectUrl,
  getTaskBudget,
  listAccounts,
  listBills,
  listSuggestedBills,
  dismissSuggestedBill,
  undismissSuggestedBill,
  listHeads,
  listRules,
  listTransactionEvidence,
  getTrends,
  listTransactions,
  putCasPassword,
  putStatementIdentity,
  putStatementPassword,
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
  FinanceValueLinkSet,
  FinanceCasScope,
  FinanceCasState,
  FinanceGmailConnection,
  FinancePayeeRuleCreate,
  FinanceRuleField,
  FinanceSettingsUpdate,
  FinanceStatementIdentityUpdate,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTrendsFilters,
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

/** Monthly spending over the feed's filter; `enabled: false` skips the read. */
export function useFinanceTrends(
  filters: FinanceTrendsFilters,
  { enabled = true }: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: queryKeys.finance.trends({ ...filters } as Record<
      string,
      unknown
    >),
    queryFn: () => getTrends(filters),
    enabled,
    // A filter or window change keeps drawing the old chart until the new one
    // lands, rather than blanking the card (and its switches) each time.
    placeholderData: keepPreviousData,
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

/** The Bill an Expense saved or earned with (#520); null when none. */
export function useValueLink(transactionId: string) {
  return useQuery({
    queryKey: queryKeys.finance.valueLink(transactionId),
    queryFn: () => getValueLink(transactionId),
    staleTime: QUERY_STALE_MS,
  });
}

export function usePutValueLink() {
  return useMutation({
    mutationFn: ({
      transactionId,
      body,
    }: {
      transactionId: string;
      body: FinanceValueLinkSet;
    }) => putValueLink(transactionId, body),
  });
}

export function useDeleteValueLink() {
  return useMutation({
    mutationFn: (transactionId: string) => deleteValueLink(transactionId),
  });
}

export function useFinanceAccounts() {
  return useQuery({
    queryKey: queryKeys.finance.accounts(),
    queryFn: () => listAccounts(),
    staleTime: QUERY_STALE_MS,
  });
}

/** Archived accounts, for the settings drawer's Restore list. */
export function useArchivedAccounts() {
  return useQuery({
    queryKey: [...queryKeys.finance.accounts(), "archived"],
    queryFn: async () =>
      (await listAccounts(true)).filter((account) => account.is_archived),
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

/** Payees the recurring detector suggests tracking as Bills (#519). */
export function useSuggestedBills() {
  return useQuery({
    queryKey: queryKeys.finance.suggestedBills(),
    queryFn: listSuggestedBills,
    staleTime: QUERY_STALE_MS,
  });
}

export function useFinanceBills() {
  return useQuery({
    queryKey: queryKeys.finance.bills(),
    queryFn: () => listBills(true),
    staleTime: QUERY_STALE_MS,
  });
}

/**
 * A saved CAS password starts a background import the client hears nothing
 * from, so settings poll while a statement is pending — for a short window
 * after the save only, never forever when Gmail is not connected.
 */
export const CAS_IMPORT_POLL_MS = 5_000;
const CAS_IMPORT_WATCH_MS = 120_000;
let casImportWatchUntil = 0;

function casPending(cas: FinanceCasState | undefined): boolean {
  return cas?.depository.status === "pending" || cas?.rta.status === "pending";
}

export function useFinanceSettings() {
  return useQuery({
    queryKey: queryKeys.finance.settings(),
    queryFn: fetchSettings,
    staleTime: 5 * 60_000,
    refetchInterval: (query) =>
      casPending(query.state.data?.cas) && Date.now() < casImportWatchUntil
        ? CAS_IMPORT_POLL_MS
        : false,
  });
}

/** CAS holdings (#359); `data === null` means the read isn't shipped yet. */
export function useFinanceHoldings() {
  const queryClient = useQueryClient();
  const settings = useFinanceSettings();
  const casMark = settings.data
    ? JSON.stringify(settings.data.cas ?? null)
    : null;
  const seenMark = useRef<string | null>(null);
  // A statement that finished importing changes the CAS state: re-read.
  useEffect(() => {
    if (casMark === null) return;
    if (seenMark.current !== null && seenMark.current !== casMark) {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.finance.holdings(),
      });
    }
    seenMark.current = casMark;
  }, [casMark, queryClient]);
  return useQuery({
    queryKey: queryKeys.finance.holdings(),
    queryFn: fetchHoldings,
    staleTime: 5 * 60_000,
  });
}

/** Open loans (#541); `data === null` means the read isn't shipped yet. */
export function useFinanceLoans() {
  return useQuery({
    queryKey: queryKeys.finance.loans(),
    queryFn: fetchLoans,
    staleTime: QUERY_STALE_MS,
  });
}

/** Live wallets (#544); `data === null` means the read isn't shipped yet. */
export function useWallets() {
  return useQuery({
    // Under the `["finance"]` family, so the finance effect refetches it too.
    queryKey: [...queryKeys.finance.all(), "wallets"],
    queryFn: fetchWallets,
    staleTime: QUERY_STALE_MS,
  });
}

/** State a wallet's balance through the account PATCH; the finance reads follow. */
export function useSetWalletBalance() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, balanceMinor }: { id: string; balanceMinor: number }) =>
      updateAccount(id, { balance_minor: balanceMinor }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.all() }),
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
    // While the first import runs or mail is still being read, keep the
    // counts moving.
    refetchInterval: (query) =>
      gmailBusy(query.state.data) ? GMAIL_BACKFILL_POLL_MS : false,
  });
}

export const GMAIL_BACKFILL_POLL_MS = 10_000;

function gmailBusy(
  connection: FinanceGmailConnection | null | undefined,
): boolean {
  return (
    connection?.backfill?.state === "running" ||
    (connection?.extraction?.pending ?? 0) > 0
  );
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

export function useUndoPayeeRule() {
  return useMutation({
    mutationFn: (undoToken: string) => undoPayeeRule(undoToken),
  });
}

export function useApplyPayeeRule() {
  return useMutation({
    mutationFn: (vars: {
      transactionId: string;
      fields?: FinanceRuleField[];
    }) => applyPayeeRule(vars.transactionId, vars.fields),
  });
}

// Rule and Gmail writes also invalidate their own reads explicitly, so the
// settings drawer is right even before the server's `finance` effect lands.

export function useCreateRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: FinancePayeeRuleCreate) => createRule(body),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.rules() }),
  });
}

export function useDeleteRule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => deleteRule(id),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.rules() }),
  });
}

/** Start Gmail consent: fetch the auth URL, then leave for Google. */
export function useConnectGmail() {
  return useMutation({
    mutationFn: async () => {
      const url = await getGmailConnectUrl();
      window.location.href = url;
    },
  });
}

export function useDisconnectGmail() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => disconnectGmail(),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.gmail() }),
  });
}

/** The balance may be left out: a wallet created without one stays unstated (#544). */
export type AccountCreateBody =
  | FinanceAccountCreate
  | Omit<FinanceAccountCreate, "balance_minor">;

export function useCreateAccount() {
  return useMutation({
    // The backend defaults a missing balance to 0 without stamping it as stated.
    mutationFn: (body: AccountCreateBody) =>
      createAccount(body as FinanceAccountCreate),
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

/** "Not a bill": hide a suggested payee for good; the second mutation undoes it. */
export function useDismissSuggestedBill() {
  return useMutation({
    mutationFn: (payeeKey: string) => dismissSuggestedBill(payeeKey),
  });
}

export function useUndismissSuggestedBill() {
  return useMutation({
    mutationFn: (payeeKey: string) => undismissSuggestedBill(payeeKey),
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

/** Save (or clear, with null) the CAS password; the drawer's state follows. */
export function useSetCasPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      scope,
      password,
    }: {
      scope: FinanceCasScope;
      password: string | null;
    }) => putCasPassword(scope, password),
    onSuccess: (state, { scope }) => {
      if (state[scope].password_set) {
        casImportWatchUntil = Date.now() + CAS_IMPORT_WATCH_MS;
      }
      return queryClient.invalidateQueries({
        queryKey: queryKeys.finance.settings(),
      });
    },
  });
}

/** Save (or clear) parts of the Statement identity; the drawer's state follows (#528). */
export function useSetStatementIdentity() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: FinanceStatementIdentityUpdate) =>
      putStatementIdentity(body),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.settings() }),
  });
}

/** Save (or clear) one card's own statement password (#528). */
export function useSetStatementPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      accountId,
      password,
    }: {
      accountId: string;
      password: string | null;
    }) => putStatementPassword(accountId, password),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.finance.settings() }),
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
