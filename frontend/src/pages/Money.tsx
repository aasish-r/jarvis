import { useMemo, useState } from "react";
import { AccountsCard } from "../components/finance/AccountsCard";
import { AvailableCard } from "../components/finance/AvailableCard";
import { BillsCard } from "../components/finance/BillsCard";
import { CaptureCard } from "../components/finance/CaptureCard";
import { ExpenseModal } from "../components/finance/ExpenseModal";
import { ExpensesCard } from "../components/finance/ExpensesCard";
import { FinanceSettingsCard } from "../components/finance/FinanceSettingsCard";
import { ReadErrorCard } from "../components/finance/ReadErrorCard";
import { ReviewStrip } from "../components/finance/ReviewStrip";
import { SpendingTrendsCard } from "../components/finance/SpendingTrendsCard";
import {
  useAcceptReviewCandidate,
  useCreateAccount,
  useCreateBill,
  useCreateExpense,
  useDisconnectMail,
  useFinanceMailConnection,
  useFinanceReviewCandidates,
  useIgnoreReviewCandidate,
  useStartMailConnect,
  useDeleteBill,
  useDeleteExpense,
  useFinanceAccounts,
  useFinanceBills,
  useFinanceHeads,
  useFinanceOverview,
  useFinanceReviewTransactions,
  useFinanceSettings,
  useFinanceTransactions,
  useFinanceTrends,
  useRestoreExpense,
  useUpdateAccount,
  useUpdateBill,
  useUpdateExpense,
  useUpdateFinanceSettings,
} from "../hooks/useFinance";
import { Banner, Button, Heading, LoadingText, Text, useToast } from "../ui";
import { readGmailCallbackNotice } from "../lib/capture";
import { formatInr } from "../lib/money";
import type {
  FinanceReviewCandidate,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionUpdate,
} from "../types/finance";
import { needsReview } from "../types/finance";

function transactionUpdateFrom(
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
  };
}

/**
 * The Money workspace: one page, the same on phone and desktop. Every number it
 * shows comes from the finance service, and every write reconciles the page's
 * caches through the server-declared `finance` effect.
 */
export function Money() {
  const toast = useToast();
  const [filters, setFilters] = useState<FinanceTransactionFilters>({
    limit: 50,
  });
  const [modal, setModal] = useState<{
    open: boolean;
    initial: FinanceTransaction | null;
  }>({ open: false, initial: null });
  const [reviewBusyId, setReviewBusyId] = useState<string | null>(null);
  const [captureBusyId, setCaptureBusyId] = useState<string | null>(null);
  const [gmailBusy, setGmailBusy] = useState(false);
  const [gmailNotice] = useState(readGmailCallbackNotice);

  const overviewQuery = useFinanceOverview();
  const headsQuery = useFinanceHeads();
  const transactionsQuery = useFinanceTransactions(filters);
  const trendsQuery = useFinanceTrends(6);
  const accountsQuery = useFinanceAccounts();
  const billsQuery = useFinanceBills();
  const settingsQuery = useFinanceSettings();
  const reviewTransactionsQuery = useFinanceReviewTransactions();
  const reviewCandidatesQuery = useFinanceReviewCandidates();
  const mailConnectionQuery = useFinanceMailConnection();

  const createExpense = useCreateExpense();
  const updateExpense = useUpdateExpense();
  const deleteExpense = useDeleteExpense();
  const restoreExpense = useRestoreExpense();
  const createAccount = useCreateAccount();
  const updateAccount = useUpdateAccount();
  const createBill = useCreateBill();
  const updateBill = useUpdateBill();
  const deleteBill = useDeleteBill();
  const updateSettings = useUpdateFinanceSettings();
  const acceptReviewCandidate = useAcceptReviewCandidate();
  const ignoreReviewCandidate = useIgnoreReviewCandidate();
  const startMailConnect = useStartMailConnect();
  const disconnectMail = useDisconnectMail();

  const heads = headsQuery.data ?? [];
  const transactions = useMemo(
    () => transactionsQuery.data?.transactions ?? [],
    [transactionsQuery.data],
  );
  // The strip reads its own unfiltered review query; the page's expense filters
  // must never empty it, and the count is never sliced.
  const reviewTransactions = useMemo(
    () =>
      (reviewTransactionsQuery.data?.transactions ?? []).filter(needsReview),
    [reviewTransactionsQuery.data],
  );

  function notifyError(message: string) {
    toast({ message, tone: "danger" });
  }

  async function handleSaveExpense(
    payload: FinanceTransactionCreate | FinanceTransactionUpdate,
  ) {
    if (modal.initial) {
      const prior = modal.initial;
      const updated = await updateExpense.mutateAsync({
        id: prior.id,
        body: payload as FinanceTransactionUpdate,
      });
      toast({
        message: "Expense updated.",
        actionLabel: "Undo",
        onAction: () =>
          void updateExpense.mutateAsync({
            id: updated.id,
            body: transactionUpdateFrom(prior),
          }),
      });
      return;
    }
    const created = await createExpense.mutateAsync(
      payload as FinanceTransactionCreate,
    );
    toast({
      message: `Expense added — ${formatInr(created.my_share_minor)}.`,
      actionLabel: "Undo",
      onAction: () => void deleteExpense.mutateAsync(created.id),
    });
  }

  async function handleDeleteExpense(transaction: FinanceTransaction) {
    try {
      await deleteExpense.mutateAsync(transaction.id);
      toast({
        message: "Expense removed.",
        actionLabel: "Undo",
        onAction: () => void restoreExpense.mutateAsync(transaction.id),
      });
    } catch (err) {
      console.error("Expense delete failed", err);
      notifyError("That expense didn't delete.");
    }
  }

  async function handleAssignHead(
    transaction: FinanceTransaction,
    headId: string,
  ) {
    setReviewBusyId(transaction.id);
    try {
      await updateExpense.mutateAsync({
        id: transaction.id,
        body: {
          head_id: headId,
          status: "posted",
          // Defensive: a partial patch on an older backend must not reset a
          // split expense's My share.
          my_share_minor: transaction.my_share_minor,
        },
      });
      toast({
        message: "Sorted.",
        actionLabel: "Undo",
        onAction: () =>
          void updateExpense.mutateAsync({
            id: transaction.id,
            body: {
              head_id: transaction.head_id,
              status: transaction.status,
              my_share_minor: transaction.my_share_minor,
            },
          }),
      });
    } catch (err) {
      console.error("Head assignment failed", err);
      notifyError("That expense didn't sort.");
    } finally {
      setReviewBusyId(null);
    }
  }

  async function handleAcceptCandidate(
    candidate: FinanceReviewCandidate,
    headId: string | null,
  ) {
    setCaptureBusyId(candidate.id);
    try {
      // One action with the suggested Head unless the owner overrode it.
      await acceptReviewCandidate.mutateAsync({
        id: candidate.id,
        body: headId ? { head_id: headId } : {},
      });
      toast({ message: "Captured expense sorted." });
    } catch (err) {
      console.error("Capture accept failed", err);
      notifyError("That capture didn't sort.");
    } finally {
      setCaptureBusyId(null);
    }
  }

  async function handleIgnoreCandidate(candidate: FinanceReviewCandidate) {
    setCaptureBusyId(candidate.id);
    try {
      await ignoreReviewCandidate.mutateAsync(candidate.id);
      toast({ message: "Capture ignored." });
    } catch (err) {
      console.error("Capture ignore failed", err);
      notifyError("That capture wasn't ignored.");
    } finally {
      setCaptureBusyId(null);
    }
  }

  async function handleConnectGmail() {
    setGmailBusy(true);
    try {
      const { auth_url } = await startMailConnect.mutateAsync();
      window.location.href = auth_url;
    } catch (err) {
      console.error("Gmail connect failed", err);
      notifyError("Couldn't start Gmail sign-in.");
      setGmailBusy(false);
    }
  }

  async function handleDisconnectGmail() {
    setGmailBusy(true);
    try {
      await disconnectMail.mutateAsync();
      toast({ message: "Gmail disconnected." });
    } catch (err) {
      console.error("Gmail disconnect failed", err);
      notifyError("Gmail didn't disconnect.");
    } finally {
      setGmailBusy(false);
    }
  }

  function handleFiltersChange(next: Partial<FinanceTransactionFilters>) {
    setFilters((current) => ({ ...current, ...next }));
  }

  const isFirstLoad = overviewQuery.isPending;
  const overviewError = overviewQuery.isError;

  return (
    <div
      data-testid="money-page"
      className="mx-auto max-w-[1100px] px-4 py-6 md:px-8 md:py-8"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Heading variant="hero" as="h1" className="font-normal">
            Money
          </Heading>
          <Text variant="muted" className="mt-1">
            What you have, what is already spoken for, and what is left.
          </Text>
        </div>
        <Button
          onClick={() => setModal({ open: true, initial: null })}
          disabled={isFirstLoad || overviewError}
        >
          Add expense
        </Button>
      </div>

      {overviewError ? (
        <Banner tone="danger" className="mt-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>Money didn't load. Your data is still there.</span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void overviewQuery.refetch()}
            >
              Try again
            </Button>
          </div>
        </Banner>
      ) : null}

      {isFirstLoad ? (
        <LoadingText className="mt-6">Loading Money…</LoadingText>
      ) : overviewQuery.data ? (
        <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="space-y-5">
            <AvailableCard overview={overviewQuery.data} />

            {reviewTransactionsQuery.isError ? (
              <ReadErrorCard
                testId="finance-review-error"
                label="Review"
                message="Review didn't load."
                onRetry={() => void reviewTransactionsQuery.refetch()}
              />
            ) : null}

            <ReviewStrip
              transactions={reviewTransactions}
              candidates={reviewCandidatesQuery.data ?? []}
              heads={heads}
              onAssign={(transaction, headId) =>
                void handleAssignHead(transaction, headId)
              }
              onAcceptCandidate={(candidate, headId) =>
                void handleAcceptCandidate(candidate, headId)
              }
              onIgnoreCandidate={(candidate) =>
                void handleIgnoreCandidate(candidate)
              }
              busyId={reviewBusyId}
              candidateBusyId={captureBusyId}
            />

            <SpendingTrendsCard
              trends={trendsQuery.data}
              loading={trendsQuery.isPending}
              error={trendsQuery.isError}
              onRetry={() => void trendsQuery.refetch()}
            />

            {transactionsQuery.isError ? (
              <Banner tone="danger">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span>Expenses didn't load.</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void transactionsQuery.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              </Banner>
            ) : (
              <ExpensesCard
                transactions={transactions}
                totalMinor={transactionsQuery.data?.total_minor ?? 0}
                heads={heads}
                filters={filters}
                onFiltersChange={handleFiltersChange}
                onEdit={(transaction) =>
                  setModal({ open: true, initial: transaction })
                }
                onDelete={(transaction) =>
                  void handleDeleteExpense(transaction)
                }
                loading={transactionsQuery.isPending}
              />
            )}
          </div>

          <div className="space-y-5">
            <CaptureCard
              connection={mailConnectionQuery.data}
              candidates={reviewCandidatesQuery.data ?? []}
              loading={mailConnectionQuery.isPending}
              error={mailConnectionQuery.isError}
              busy={gmailBusy}
              notice={gmailNotice}
              onConnect={() => void handleConnectGmail()}
              onDisconnect={() => void handleDisconnectGmail()}
              onRetry={() => void mailConnectionQuery.refetch()}
            />

            {accountsQuery.isError ? (
              <ReadErrorCard
                testId="finance-accounts-error"
                label="Accounts"
                message="Accounts didn't load."
                onRetry={() => void accountsQuery.refetch()}
              />
            ) : (
              <AccountsCard
                accounts={accountsQuery.data ?? []}
                onCreate={async (body) => {
                  const account = await createAccount.mutateAsync(body);
                  toast({
                    // An account cannot be deleted; the reversible action is
                    // archiving it, so the toast says what the action does.
                    message: "Account added.",
                    actionLabel: "Archive",
                    onAction: () =>
                      void updateAccount.mutateAsync({
                        id: account.id,
                        body: { is_archived: true },
                      }),
                  });
                }}
                onUpdate={async (id, body) => {
                  const prior = (accountsQuery.data ?? []).find(
                    (account) => account.id === id,
                  );
                  await updateAccount.mutateAsync({ id, body });
                  if (prior) {
                    toast({
                      message: "Account updated.",
                      actionLabel: "Undo",
                      onAction: () =>
                        void updateAccount.mutateAsync({
                          id,
                          body: {
                            name: prior.name,
                            kind: prior.kind,
                            balance_minor: prior.balance_minor,
                            last4: prior.last4,
                          },
                        }),
                    });
                  }
                }}
              />
            )}

            {billsQuery.isError ? (
              <ReadErrorCard
                testId="finance-bills-error"
                label="Bills"
                message="Bills didn't load."
                onRetry={() => void billsQuery.refetch()}
              />
            ) : (
              <BillsCard
                bills={billsQuery.data ?? []}
                onCreate={async (body) => {
                  const bill = await createBill.mutateAsync(body);
                  toast({
                    message: "Bill added.",
                    actionLabel: "Undo",
                    onAction: () => void deleteBill.mutateAsync(bill.id),
                  });
                }}
                onUpdate={async (id, body) => {
                  const prior = (billsQuery.data ?? []).find(
                    (bill) => bill.id === id,
                  );
                  await updateBill.mutateAsync({ id, body });
                  if (prior) {
                    toast({
                      message: "Bill updated.",
                      actionLabel: "Undo",
                      onAction: () =>
                        void updateBill.mutateAsync({
                          id,
                          body: {
                            name: prior.name,
                            amount_minor: prior.amount_minor,
                            due_on: prior.due_on,
                            recurrence: prior.recurrence,
                            is_active: prior.is_active,
                            head_id: prior.head_id,
                            account_id: prior.account_id,
                          },
                        }),
                    });
                  }
                }}
                onDelete={async (id) => {
                  const prior = (billsQuery.data ?? []).find(
                    (bill) => bill.id === id,
                  );
                  await deleteBill.mutateAsync(id);
                  if (prior) {
                    toast({
                      message: "Bill removed.",
                      actionLabel: "Undo",
                      onAction: () =>
                        void createBill.mutateAsync({
                          name: prior.name,
                          amount_minor: prior.amount_minor,
                          due_on: prior.due_on,
                          recurrence: prior.recurrence,
                          is_active: prior.is_active,
                          head_id: prior.head_id,
                          account_id: prior.account_id,
                        }),
                    });
                  }
                }}
              />
            )}

            {settingsQuery.isError ? (
              <ReadErrorCard
                testId="finance-settings-error"
                label="Settings"
                message="Money settings didn't load."
                onRetry={() => void settingsQuery.refetch()}
              />
            ) : settingsQuery.data ? (
              <FinanceSettingsCard
                settings={settingsQuery.data}
                onSave={async (body) => {
                  const prior = settingsQuery.data;
                  await updateSettings.mutateAsync(body);
                  if (prior) {
                    toast({
                      message: "Money settings saved.",
                      actionLabel: "Undo",
                      onAction: () =>
                        void updateSettings.mutateAsync({
                          payday_day: prior.payday_day,
                          buffer_minor: prior.buffer_minor,
                        }),
                    });
                  }
                }}
              />
            ) : null}
          </div>
        </div>
      ) : null}

      <ExpenseModal
        open={modal.open}
        mode={modal.initial ? "edit" : "create"}
        initial={modal.initial}
        heads={heads}
        accounts={accountsQuery.data ?? []}
        onClose={() => setModal({ open: false, initial: null })}
        onSave={handleSaveExpense}
      />
    </div>
  );
}
