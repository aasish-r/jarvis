import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { queryKeys } from "../lib/queryKeys";
import { CashFlowSummary } from "../components/finance/CashFlowSummary";
import { TransactionModal } from "../components/finance/TransactionModal";
import { AvailableLine } from "../components/finance/AvailableLine";
import { GmailStatusChip } from "../components/finance/GmailStatusChip";
import { HoldingsDrawer } from "../components/finance/HoldingsDrawer";
import {
  flattenFeed,
  NO_HEAD,
  payeeOf,
  transactionUpdateFrom,
} from "../components/finance/ledger";
import { MoneyFeed, type FeedFilter } from "../components/finance/MoneyFeed";
import { MoneySettingsDrawer } from "../components/finance/MoneySettingsDrawer";
import { ReadErrorCard } from "../components/finance/ReadErrorCard";
import { TransactionDrawer } from "../components/finance/TransactionDrawer";
import { WhereItWent } from "../components/finance/WhereItWent";
import {
  useApplyPayeeRule,
  useUndoPayeeRule,
  useCreateExpense,
  useDeleteExpense,
  useFinanceAccounts,
  useFinanceFeed,
  useFinanceHeads,
  useFinanceHoldings,
  useFinanceMonth,
  useFinanceOverview,
  useGmailConnection,
  useRestoreExpense,
  useUpdateExpense,
} from "../hooks/useFinance";
import { useGmailConnectAction, useUndoToast } from "../hooks/useMoneyActions";
import { todayLocalIso } from "../lib/dates";
import {
  formatInr,
  formatMonthLong,
  monthOf,
  shiftMonth,
  transactionTitle,
} from "../lib/money";
import {
  Button,
  Card,
  EmptyState,
  Heading,
  IconButton,
  LoadingText,
  Text,
  useToast,
} from "../ui";
import type {
  FinanceReviewOption,
  FinanceRuleField,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionUpdate,
} from "../types/finance";

const FILTER_PARAMS: Record<FeedFilter, Partial<FinanceTransactionFilters>> = {
  all: {},
  spending: { direction: ["expense", "refund"] },
  invested: { direction: "investment" },
  moved: { direction: "transfer" },
  family: { direction: "family" },
  review: { needs_review: true },
};

/** Read and clear the `?gmail=connected|error` the OAuth callback lands with. */
function takeGmailReturn(): "connected" | "error" | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.search);
  const value = params.get("gmail");
  if (value !== "connected" && value !== "error") return null;
  params.delete("gmail");
  const query = params.toString();
  window.history.replaceState(
    window.history.state,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
  );
  return value;
}

/** The rule fields the owner actually changed in this save (none: server default). */
function correctedRuleFields(
  prior: FinanceTransaction,
  patch: FinanceTransactionUpdate,
): FinanceRuleField[] | undefined {
  const fields: FinanceRuleField[] = [];
  if (patch.head_id !== undefined && patch.head_id !== prior.head_id) {
    fields.push("head_id");
  }
  if (patch.direction !== undefined && patch.direction !== prior.direction) {
    fields.push("direction");
  }
  if (
    patch.tags !== undefined &&
    patch.tags.join("\u0000") !== (prior.tags ?? []).join("\u0000")
  ) {
    fields.push("tags");
  }
  if (patch.title !== undefined && (patch.title ?? null) !== prior.title) {
    fields.push("title");
  }
  return fields.length > 0 ? fields : undefined;
}

/**
 * "HDFC Bank ••2210 confirmed · 3 added": the account named by the question the
 * owner answered ("Is HDFC Bank ••2210 yours?") and the rows that waited on it.
 */
function accountConfirmedMessage(
  transaction: FinanceTransaction,
  waiting: number,
): string {
  const named = /^Is (.+) yours\?$/.exec(transaction.review_question ?? "");
  const account = named?.[1] ?? transaction.account_name ?? "Account";
  return `${account} confirmed · ${Math.max(waiting, 1)} added`;
}

/**
 * The Money workspace: the month's cash flow over one AI-titled, day-grouped
 * feed. Every number comes from the finance service, and every write
 * reconciles the page's caches through the server-declared `finance` effect.
 */
export function Money() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const today = todayLocalIso();
  const currentMonth = monthOf(today);
  const [month, setMonth] = useState(currentMonth);
  const [filter, setFilter] = useState<FeedFilter>("all");
  const [headId, setHeadId] = useState<string | null>(null);
  const [tag, setTag] = useState<string | null>(null);
  const [opened, setOpened] = useState<FinanceTransaction | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [holdingsOpen, setHoldingsOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const feedFilters = useMemo<FinanceTransactionFilters>(
    () => ({
      month,
      ...FILTER_PARAMS[filter],
      ...(headId ? { head_id: headId } : {}),
      ...(tag ? { tag } : {}),
    }),
    [month, filter, headId, tag],
  );

  const monthQuery = useFinanceMonth(month);
  const overviewQuery = useFinanceOverview();
  const headsQuery = useFinanceHeads();
  const accountsQuery = useFinanceAccounts();
  const gmailQuery = useGmailConnection();
  const holdingsQuery = useFinanceHoldings();
  const feedQuery = useFinanceFeed(feedFilters);

  const createExpense = useCreateExpense();
  const updateExpense = useUpdateExpense();
  const deleteExpense = useDeleteExpense();
  const restoreExpense = useRestoreExpense();
  const applyRule = useApplyPayeeRule();
  const undoRule = useUndoPayeeRule();
  const { connect: handleConnectGmail, connecting: gmailConnecting } =
    useGmailConnectAction();
  const undoToast = useUndoToast();

  const heads = useMemo(() => headsQuery.data ?? [], [headsQuery.data]);
  const accounts = useMemo(
    () => accountsQuery.data ?? [],
    [accountsQuery.data],
  );
  const rows = useMemo(
    () => flattenFeed(feedQuery.data?.pages ?? []),
    [feedQuery.data],
  );
  // The drawer holds its own snapshot: a background refetch that filters the
  // row out of the feed must not unmount it mid-edit.
  const openTransaction = opened
    ? (rows.find((row) => row.id === opened.id) ?? opened)
    : null;

  useEffect(() => {
    const result = takeGmailReturn();
    if (result === "connected") {
      toast({ message: "Gmail connected. Importing the last six months…" });
    } else if (result === "error") {
      toast({ message: "Gmail didn't connect. Try again.", tone: "danger" });
    }
  }, [toast]);

  function notifyError(message: string) {
    toast({ message, tone: "danger" });
  }

  function selectMonth(next: string) {
    setMonth(next);
    setHeadId(null);
    setTag(null);
  }

  async function handleAdd(payload: FinanceTransactionCreate) {
    const created = await createExpense.mutateAsync(payload);
    undoToast({
      message: `Added — ${formatInr(created.amount_minor)}.`,
      undo: () => deleteExpense.mutateAsync(created.id),
    });
  }

  /** Put a row back exactly as it was: the split, tags and any question. */
  function restoreRow(prior: FinanceTransaction) {
    return updateExpense.mutateAsync({
      id: prior.id,
      body: transactionUpdateFrom(prior),
    });
  }

  async function handleAnswer(
    transaction: FinanceTransaction,
    option: FinanceReviewOption,
  ) {
    setBusyId(transaction.id);
    // Counted before the answer: the rows that wait on the same account question.
    const waitingOnAccount = rows.filter(
      (row) =>
        row.status === "needs_review" &&
        row.account_id === transaction.account_id &&
        row.review_question === transaction.review_question,
    ).length;
    try {
      await updateExpense.mutateAsync({
        id: transaction.id,
        body: { ...option.patch, status: "posted" },
      });
      if (option.patch.account_answer || option.patch.duplicate_answer) {
        // An account answer changes every row waiting on it (posted, or
        // removed with the account), not just this one; a repeat leaves.
        await queryClient.invalidateQueries({
          queryKey: queryKeys.finance.all(),
        });
      }
      if (option.patch.account_answer === "not_mine") {
        // The rows and the account are removed together; the other rows' ids
        // aren't known here, so there is no honest one-tap undo.
        toast({
          message: "Account removed. Restore it from Money settings.",
        });
        return;
      }
      if (option.patch.duplicate_answer === "same") {
        // The repeat leaves the feed; undo restores it like any delete.
        undoToast({
          message: "Removed the repeat.",
          undo: () => restoreExpense.mutateAsync(transaction.id),
        });
        return;
      }
      if (option.patch.account_answer === "mine") {
        // Confirming posts every row that waited on this account; a row-level
        // Undo would revert only this one, so none is offered.
        toast({
          message: accountConfirmedMessage(transaction, waitingOnAccount),
        });
        return;
      }
      undoToast({ message: "Got it.", undo: () => restoreRow(transaction) });
    } catch (err) {
      console.error("Review answer failed", err);
      notifyError("That answer didn't save.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleSave(
    prior: FinanceTransaction,
    body: FinanceTransactionUpdate,
    alwaysForPayee: boolean,
  ) {
    // Saving a row that asked a question answers it.
    const patch: FinanceTransactionUpdate =
      prior.status === "needs_review" ? { ...body, status: "posted" } : body;
    await updateExpense.mutateAsync({ id: prior.id, body: patch });
    // Undo reverts this row's edit; when a rule rode on it, the rule and its
    // re-application across past rows are undone first (one tap undoes both).
    const undo = () => restoreRow(prior);

    if (!alwaysForPayee) {
      undoToast({ message: "Saved.", undo });
      return;
    }
    const payee = payeeOf(prior) ?? transactionTitle(prior);
    try {
      const result = await applyRule.mutateAsync({
        transactionId: prior.id,
        fields: correctedRuleFields(prior, patch),
      });
      const undoWithRule = async () => {
        if (result.undo_token) {
          const restored = await undoRule.mutateAsync(result.undo_token);
          if (!restored) {
            toast({
              message: `The rule for ${payee} can no longer be undone. Remove it in Money settings.`,
            });
          }
        }
        await restoreRow(prior);
      };
      undoToast({
        message:
          result.applied_count > 0
            ? `Saved, and applied to ${result.applied_count} more from ${payee}.`
            : `Saved. New mail from ${payee} will follow this.`,
        undo: undoWithRule,
      });
    } catch (err) {
      console.error("Payee rule failed", err);
      notifyError(`Saved, but the rule for ${payee} didn't save.`);
    }
  }

  async function handleDelete(transaction: FinanceTransaction) {
    await deleteExpense.mutateAsync(transaction.id);
    undoToast({
      message: "Removed.",
      undo: () => restoreExpense.mutateAsync(transaction.id),
    });
  }

  function showWaiting() {
    setFilter("review");
    setHeadId(null);
    setTag(null);
  }

  const monthData = monthQuery.data;
  const filtersActive = filter !== "all" || headId !== null || tag !== null;
  const gmailDisconnected = gmailQuery.data?.status === "disconnected";
  const headName = headId
    ? (monthData?.by_head.find((head) => (head.head_id ?? NO_HEAD) === headId)
        ?.name ??
      heads.find((head) => head.id === headId)?.name ??
      "Head")
    : null;

  const empty = filtersActive ? (
    <Card data-testid="money-feed-empty" padding="md">
      <EmptyState>Nothing matches these filters this month.</EmptyState>
    </Card>
  ) : gmailDisconnected ? (
    <Card data-testid="money-feed-empty" padding="lg">
      <Heading variant="section">Connect Gmail to fill Money</Heading>
      <Text variant="muted" className="mt-1 block">
        Jarvis reads your bank, card, receipt and investment mail and books each
        transaction with a title and a Head. You can still add one by hand.
      </Text>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button loading={gmailConnecting} onClick={handleConnectGmail}>
          Connect Gmail
        </Button>
        <Button variant="ghost" onClick={() => setAddOpen(true)}>
          Add by hand
        </Button>
      </div>
    </Card>
  ) : (
    <Card data-testid="money-feed-empty" padding="md">
      <EmptyState>Nothing this month yet.</EmptyState>
    </Card>
  );

  return (
    <div
      data-testid="money-page"
      className="mx-auto max-w-[1100px] px-4 py-6 md:px-8 md:py-8"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Heading variant="hero" as="h1" className="font-normal">
            Money
          </Heading>
          <div className="flex items-center gap-1">
            <IconButton
              label="Previous month"
              size="md"
              onClick={() => selectMonth(shiftMonth(month, -1))}
            >
              ‹
            </IconButton>
            <Text
              variant="body-strong"
              data-testid="money-month-label"
              className="min-w-32 text-center"
            >
              {formatMonthLong(month)}
            </Text>
            <IconButton
              label="Next month"
              size="md"
              disabled={month >= currentMonth}
              onClick={() => selectMonth(shiftMonth(month, 1))}
            >
              ›
            </IconButton>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <GmailStatusChip
            connection={gmailQuery.data}
            onConnect={handleConnectGmail}
            connecting={gmailConnecting}
          />
          <Button size="sm" onClick={() => setAddOpen(true)}>
            Add
          </Button>
          <IconButton
            label="Money settings"
            size="md"
            onClick={() => setSettingsOpen(true)}
          >
            ⚙
          </IconButton>
        </div>
      </header>

      <div className="mt-5 space-y-3">
        {monthQuery.isPending ? (
          <LoadingText>Loading the month…</LoadingText>
        ) : monthQuery.isError || !monthData ? (
          <ReadErrorCard
            testId="money-month-error"
            label="This month"
            message="This month didn't load."
            onRetry={() => void monthQuery.refetch()}
          />
        ) : (
          <CashFlowSummary
            month={monthData}
            onShowWaiting={showWaiting}
            holdings={holdingsQuery.data}
            onShowHoldings={() => setHoldingsOpen(true)}
          />
        )}

        {overviewQuery.isError ? (
          <ReadErrorCard
            testId="finance-available-error"
            label="Available"
            message="Available didn't load."
            onRetry={() => void overviewQuery.refetch()}
          />
        ) : overviewQuery.data ? (
          <AvailableLine overview={overviewQuery.data} />
        ) : null}
      </div>

      {/* `grid-cols-1` is `minmax(0,1fr)`: an implicit track would grow to
          its widest row and push the page past a phone's viewport. */}
      <div
        data-testid="money-columns"
        className="mt-5 grid grid-cols-1 gap-5 md:grid-cols-[280px_minmax(0,1fr)] lg:grid-cols-[320px_minmax(0,1fr)]"
      >
        <div
          data-testid="money-where-column"
          className="min-w-0 md:sticky md:top-4 md:self-start"
        >
          {monthData ? (
            <WhereItWent
              month={monthData}
              selectedHeadId={headId}
              selectedTag={tag}
              onSelectHead={setHeadId}
              onSelectTag={setTag}
            />
          ) : null}
        </div>

        <MoneyFeed
          rows={rows}
          accounts={accounts}
          today={today}
          filter={filter}
          onFilterChange={setFilter}
          needsReviewCount={monthData?.needs_review_count ?? 0}
          headFilter={
            headId && headName ? { id: headId, name: headName } : null
          }
          tagFilter={tag}
          onClearHead={() => setHeadId(null)}
          onClearTag={() => setTag(null)}
          loading={feedQuery.isPending}
          error={feedQuery.isError}
          onRetry={() => void feedQuery.refetch()}
          hasMore={Boolean(feedQuery.hasNextPage)}
          loadingMore={feedQuery.isFetchingNextPage}
          onLoadMore={() => void feedQuery.fetchNextPage()}
          onOpen={setOpened}
          onAnswer={(transaction, option) =>
            void handleAnswer(transaction, option)
          }
          busyId={busyId}
          empty={empty}
        />
      </div>

      <TransactionDrawer
        transaction={openTransaction}
        heads={heads}
        accounts={accounts}
        onClose={() => setOpened(null)}
        onSave={handleSave}
        onDelete={handleDelete}
      />

      <HoldingsDrawer
        holdings={holdingsQuery.data ?? null}
        open={holdingsOpen}
        onClose={() => setHoldingsOpen(false)}
      />

      <MoneySettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
      />

      <TransactionModal
        open={addOpen}
        heads={heads}
        accounts={accounts}
        onClose={() => setAddOpen(false)}
        onSave={handleAdd}
      />
    </div>
  );
}
