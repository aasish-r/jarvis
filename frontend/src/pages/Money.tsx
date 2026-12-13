import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { apiErrorOf } from "../api/errors";
import { queryKeys } from "../lib/queryKeys";
import { useRevealConversation } from "../components/conversationReveal";
import { useConversationSpine } from "../components/useConversationSpine";
import { OccasionCard } from "../components/finance/OccasionCard";
import { useJustChanged } from "../components/finance/useJustChanged";
import { CashFlowSummary } from "../components/finance/CashFlowSummary";
import { TransactionModal } from "../components/finance/TransactionModal";
import { GmailStatusChip } from "../components/finance/GmailStatusChip";
import { HoldingsDrawer } from "../components/finance/HoldingsDrawer";
import {
  flattenFeed,
  NO_HEAD,
  payeeOf,
  transactionUpdateFrom,
} from "../components/finance/ledger";
import {
  SpendingTrendsCard,
  type ChartMonths,
} from "../components/finance/SpendingTrendsCard";
import { MoneyFeed, type FeedFilter } from "../components/finance/MoneyFeed";
import { MoneySettingsDrawer } from "../components/finance/MoneySettingsDrawer";
import { TodaySection } from "../components/finance/TodaySection";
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
  useFinanceLoans,
  useSetWalletBalance,
  useWallets,
  useFinanceMonth,
  useFinanceTransactions,
  useFinanceTrends,
  useDismissOccasion,
  useFinanceOverview,
  useOccasions,
  useRestoreOccasion,
  useGmailConnection,
  useRestoreExpense,
  useUpdateExpense,
} from "../hooks/useFinance";
import { useGmailConnectAction, useUndoToast } from "../hooks/useMoneyActions";
import { todayLocalIso } from "../lib/dates";
import { seedComposer } from "../lib/composerSeed";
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
  FinanceRuleField,
  FinanceOccasion,
  FinanceTransaction,
  FinanceTransactionCreate,
  FinanceTransactionFilters,
  FinanceTransactionUpdate,
  FinanceTrendsFilters,
} from "../types/finance";

const FILTER_PARAMS: Record<FeedFilter, Partial<FinanceTransactionFilters>> = {
  all: {},
  spending: { direction: ["expense", "refund"] },
  invested: { direction: "investment" },
  moved: { direction: "transfer" },
  family: { direction: "family" },
  review: { needs_review: true },
};

/** The types that never count as spending: the chart has nothing to draw. */
const CHART_HIDDEN_FILTERS: readonly FeedFilter[] = [
  "invested",
  "moved",
  "family",
  "review",
];

/** One row is enough: only the filter's `total_count` is read. */
const WAITING_COUNT_FILTERS: FinanceTransactionFilters = {
  needs_review: true,
  limit: 1,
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
 * The page state a link can carry: `?filter=review` (the bell's "N more on
 * Money") opens on Needs a look, and `?month=YYYY-MM` on that month. Opening a
 * question in the Conversation writes both back into the history entry, so
 * Back returns to the same view.
 */
function urlState(
  search: string,
  currentMonth: string,
): {
  filter: FeedFilter | null;
  month: string | null;
} {
  const params = new URLSearchParams(search);
  const month = params.get("month");
  return {
    filter: params.get("filter") === "review" ? "review" : null,
    month:
      month && /^\d{4}-\d{2}$/.test(month) && month <= currentMonth
        ? month
        : null,
  };
}

/** A 404/409 from the seed: the row was answered or removed since the page loaded. */
function isGone(err: unknown): boolean {
  const status = apiErrorOf(err).status;
  return status === 404 || status === 409;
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
  const location = useLocation();
  const [month, setMonth] = useState(
    () => urlState(location.search, currentMonth).month ?? currentMonth,
  );
  const [filter, setFilter] = useState<FeedFilter>(
    () => urlState(location.search, currentMonth).filter ?? "all",
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const navigate = useNavigate();
  // A link into an already-mounted Money (the bell's "N more on Money" while on
  // /money) changes only the URL: follow it on every navigation.
  useEffect(() => {
    const linked = urlState(location.search, currentMonth);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the URL is an external input
    if (linked.filter) setFilter(linked.filter);
    if (linked.month) setMonth(linked.month);
    // `location.key` changes on every navigation, even to the same URL.
  }, [location.key, location.search, currentMonth]);
  const { startMoneyReview } = useConversationSpine();
  const revealConversation = useRevealConversation();
  const [headId, setHeadId] = useState<string | null>(null);
  const [tag, setTag] = useState<string | null>(null);
  const [chartMonths, setChartMonths] = useState<ChartMonths>(6);
  const [opened, setOpened] = useState<FinanceTransaction | null>(null);
  const [holdingsOpen, setHoldingsOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const feedFilters = useMemo<FinanceTransactionFilters>(
    () => ({
      // Needs a look is every waiting row, not one month's: a six-month import
      // stages rows across months, and the button counts them all.
      ...(filter === "review" ? {} : { month }),
      ...FILTER_PARAMS[filter],
      ...(headId ? { head_id: headId } : {}),
      ...(tag ? { tag } : {}),
    }),
    [month, filter, headId, tag],
  );

  // The chart is the feed's filter over time: its Head, tag and type, but not
  // its month (that is the x axis) and not the review state.
  const showChart = !CHART_HIDDEN_FILTERS.includes(filter);
  const trendsFilters = useMemo<FinanceTrendsFilters>(
    () => ({
      months: chartMonths,
      direction: FILTER_PARAMS[filter].direction,
      ...(headId ? { head_id: headId } : {}),
      ...(tag ? { tag } : {}),
    }),
    [chartMonths, filter, headId, tag],
  );
  const trendsQuery = useFinanceTrends(trendsFilters, { enabled: showChart });

  const monthQuery = useFinanceMonth(month);
  const overviewQuery = useFinanceOverview();
  const headsQuery = useFinanceHeads();
  const accountsQuery = useFinanceAccounts();
  const gmailQuery = useGmailConnection();
  const holdingsQuery = useFinanceHoldings();
  const loansQuery = useFinanceLoans();
  const walletsQuery = useWallets();
  const setWalletBalance = useSetWalletBalance();
  const feedQuery = useFinanceFeed(feedFilters);
  // The all-months waiting count behind the "Needs a look" button.
  const waitingQuery = useFinanceTransactions(WAITING_COUNT_FILTERS);

  const createExpense = useCreateExpense();
  const updateExpense = useUpdateExpense();
  const deleteExpense = useDeleteExpense();
  const restoreExpense = useRestoreExpense();
  const applyRule = useApplyPayeeRule();
  const undoRule = useUndoPayeeRule();
  const { connect: handleConnectGmail, connecting: gmailConnecting } =
    useGmailConnectAction();
  const undoToast = useUndoToast();
  const occasionsQuery = useOccasions();
  const dismissOccasion = useDismissOccasion();
  const restoreOccasion = useRestoreOccasion();

  const heads = useMemo(() => headsQuery.data ?? [], [headsQuery.data]);
  const accounts = useMemo(
    () => accountsQuery.data ?? [],
    [accountsQuery.data],
  );
  const rows = useMemo(
    () => flattenFeed(feedQuery.data?.pages ?? []),
    [feedQuery.data],
  );
  const justChanged = useJustChanged(rows);
  const occasion = occasionsQuery.data?.[0] ?? null;
  // The drawer holds its own snapshot: a background refetch that filters the
  // row out of the feed must not unmount it mid-edit.
  const openTransaction = opened
    ? (rows.find((row) => row.id === opened.id) ?? opened)
    : null;

  useEffect(() => {
    const result = takeGmailReturn();
    if (result === "connected") {
      toast({ message: "Gmail connected. Importing the last two years…" });
    } else if (result === "error") {
      toast({ message: "Gmail didn't connect. Try again.", tone: "danger" });
    }
  }, [toast]);

  function notifyError(message: string) {
    toast({ message, tone: "danger" });
  }

  /** "Name it": the reference goes into the Jarvis box and the rail opens. */
  function handleNameIt(occasion: FinanceOccasion) {
    revealConversation();
    seedComposer(`${occasion.reference} `);
  }

  /** "Not together": hide that day's card, with an Undo toast. */
  async function handleNotTogether(occasion: FinanceOccasion) {
    try {
      await dismissOccasion.mutateAsync(occasion.day);
    } catch {
      notifyError("Couldn't hide that. Try again.");
      return;
    }
    undoToast({
      message: "Okay, not one occasion.",
      undo: () => restoreOccasion.mutateAsync(occasion.day),
    });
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

  /**
   * A "Needs a look" row is answered in the Conversation — the same review a
   * bell Money item opens — so there is one answering surface: the Pane keeps
   * the one-tap answers and the evidence, and the owner can also just say what
   * it is. Every answer still reconciles this page through the finance effect.
   */
  async function handleReview(transaction: FinanceTransaction) {
    setBusyId(transaction.id);
    try {
      await startMoneyReview(transaction.id);
      // The Pane lives beside the Conversation at `/` (a workspace route shows
      // the workspace, not the Panel Set), so the review navigates home. Keep
      // this view in the history entry so Back returns to the same month and
      // filter.
      const search = new URLSearchParams({ month });
      if (filter === "review") search.set("filter", "review");
      navigate(
        { pathname: location.pathname, search: `?${search.toString()}` },
        { replace: true },
      );
      revealConversation();
      navigate("/");
    } catch (err) {
      if (isGone(err)) {
        // Answered or removed elsewhere since this page loaded: refresh it.
        await queryClient.invalidateQueries({
          queryKey: queryKeys.finance.all(),
        });
        notifyError("That one no longer needs a look.");
      } else {
        console.error("Opening the review failed", err);
        notifyError("That question didn't open. Try again.");
      }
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
    const saved = await updateExpense.mutateAsync({
      id: prior.id,
      body: patch,
    });
    // Undo reverts this row's edit; when a rule rode on it, the rule and its
    // re-application across past rows are undone first (one tap undoes both).
    const undo = () => restoreRow(prior);

    if (!alwaysForPayee) {
      undoToast({ message: "Saved.", undo });
      return saved;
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
    return saved;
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
      className="@container mx-auto max-w-[1100px] px-4 py-6 md:px-8 md:py-8"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Heading variant="hero" as="h1" className="font-normal">
            Money
          </Heading>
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

      <div className="mt-5">
        <TodaySection
          overview={overviewQuery.data}
          availableError={
            overviewQuery.isError ? (
              <ReadErrorCard
                testId="finance-available-error"
                label="Available"
                message="Available didn't load."
                onRetry={() => void overviewQuery.refetch()}
              />
            ) : undefined
          }
          loans={loansQuery.data}
          wallets={walletsQuery.data}
          holdings={holdingsQuery.data}
          onSetBalance={async (id, balanceMinor) => {
            await setWalletBalance.mutateAsync({ id, balanceMinor });
          }}
          onShowHoldings={() => setHoldingsOpen(true)}
        />
      </div>

      <section data-testid="money-month-section" className="mt-6 space-y-3">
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
          <CashFlowSummary month={monthData} onShowWaiting={showWaiting} />
        )}

        {/* `grid-cols-1` is `minmax(0,1fr)`: an implicit track would grow to
          its widest row and push the page past a phone's viewport. */}
        <div
          data-testid="money-columns"
          className="grid grid-cols-1 gap-5 @4xl:grid-cols-[280px_minmax(0,1fr)] @5xl:grid-cols-[320px_minmax(0,1fr)]"
        >
          <div
            data-testid="money-where-column"
            className="min-w-0 @4xl:sticky @4xl:top-4 @4xl:self-start"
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

          <div className="min-w-0 space-y-5">
            {occasion ? (
              <OccasionCard
                occasion={occasion}
                onNameIt={handleNameIt}
                onNotTogether={(item) => void handleNotTogether(item)}
              />
            ) : null}
            {showChart ? (
              <SpendingTrendsCard
                trends={trendsQuery.data}
                loading={trendsQuery.isPending}
                error={trendsQuery.isError}
                onRetry={() => void trendsQuery.refetch()}
                testId="money-trends"
                selectedMonth={month}
                onSelectMonth={setMonth}
                months={chartMonths}
                onMonthsChange={setChartMonths}
                showHeads={false}
              />
            ) : null}
            <MoneyFeed
              rows={rows}
              accounts={accounts}
              today={today}
              filter={filter}
              onFilterChange={setFilter}
              needsReviewCount={
                waitingQuery.data?.total_count ??
                monthData?.needs_review_count ??
                0
              }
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
              onReview={(transaction) => void handleReview(transaction)}
              busyId={busyId}
              empty={empty}
              justChanged={justChanged}
            />
          </div>
        </div>
      </section>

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
