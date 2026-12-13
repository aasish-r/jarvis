import type { ReactNode } from "react";
import {
  Button,
  Card,
  Chip,
  LoadingText,
  OptionRow,
  SectionLabel,
  Text,
  cn,
  type TextTone,
} from "../../ui";
import { formatFeedDay, transactionTitle } from "../../lib/money";
import type { FinanceAccount, FinanceTransaction } from "../../types/finance";
import { ReadErrorCard } from "./ReadErrorCard";
import {
  accountLabel,
  feedAmount,
  shareParts,
  groupByDay,
  type AmountTone,
} from "./ledger";

export type FeedFilter =
  | "all"
  | "spending"
  | "invested"
  | "moved"
  | "family"
  | "review";

interface Props {
  rows: FinanceTransaction[];
  accounts: FinanceAccount[];
  today: string;
  filter: FeedFilter;
  onFilterChange(next: FeedFilter): void;
  needsReviewCount: number;
  /** Active Head / tag filters from "Where it went", each clearable here. */
  headFilter: { id: string; name: string } | null;
  tagFilter: string | null;
  onClearHead(): void;
  onClearTag(): void;
  loading: boolean;
  error: boolean;
  onRetry(): void;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore(): void;
  onOpen(transaction: FinanceTransaction): void;
  /**
   * Opens a "Needs a look" row's question in the Conversation, where the owner
   * taps an answer or says it in words (the one review surface).
   */
  onReview(transaction: FinanceTransaction): void;
  /** The row whose review is being opened, so its question shows progress. */
  busyId: string | null;
  /** What to show when the month has no rows under the active filters. */
  empty: ReactNode;
  /** Rows changed since the page loaded: id to "Tagged just now" / "Updated just now". */
  justChanged?: Map<string, string>;
}

const FILTERS: { id: Exclude<FeedFilter, "review">; label: string }[] = [
  { id: "all", label: "All" },
  { id: "spending", label: "Spending" },
  { id: "invested", label: "Invested" },
  { id: "moved", label: "Moved" },
  { id: "family", label: "Family" },
];

const AMOUNT_TONE: Record<AmountTone, TextTone> = {
  spend: "primary",
  unshared: "muted",
  credit: "primary",
  invested: "gold",
  moved: "dim",
  family: "secondary",
};

/**
 * The one ledger: every transaction of the month, newest first, grouped by
 * day. A row that needs a look shows its question; tapping the question opens
 * it in the Conversation (the bell's Money review, with the one-tap answers and
 * the evidence), and tapping the row itself opens the detail drawer.
 */
export function MoneyFeed(props: Props) {
  const {
    rows,
    filter,
    onFilterChange,
    needsReviewCount,
    headFilter,
    tagFilter,
    onClearHead,
    onClearTag,
  } = props;

  return (
    <section data-testid="money-feed" className="min-w-0 space-y-3">
      <div
        className="flex flex-wrap items-center gap-1.5"
        role="group"
        aria-label="Feed filter"
      >
        {FILTERS.map((option) => (
          <Button
            key={option.id}
            size="sm"
            variant={filter === option.id ? "primary" : "ghost"}
            aria-pressed={filter === option.id}
            onClick={() => onFilterChange(option.id)}
          >
            {option.label}
          </Button>
        ))}
        <Button
          size="sm"
          variant={filter === "review" ? "primary" : "ghost"}
          aria-pressed={filter === "review"}
          onClick={() => onFilterChange("review")}
        >
          {`Needs a look (${needsReviewCount})`}
        </Button>
        {headFilter ? (
          <Button
            size="sm"
            variant="gold-outline"
            aria-label={`Clear ${headFilter.name} filter`}
            onClick={onClearHead}
          >
            {headFilter.name} ✕
          </Button>
        ) : null}
        {tagFilter ? (
          <Button
            size="sm"
            variant="gold-outline"
            aria-label={`Clear #${tagFilter} filter`}
            onClick={onClearTag}
          >
            #{tagFilter} ✕
          </Button>
        ) : null}
      </div>

      <FeedBody {...props} rows={rows} />
    </section>
  );
}

function FeedBody({
  rows,
  accounts,
  today,
  loading,
  error,
  onRetry,
  hasMore,
  loadingMore,
  onLoadMore,
  onOpen,
  onReview,
  busyId,
  empty,
  justChanged,
}: Props) {
  if (loading) return <LoadingText>Loading transactions…</LoadingText>;
  if (error) {
    return (
      <ReadErrorCard
        testId="money-feed-error"
        label="Transactions"
        message="Transactions didn't load."
        onRetry={onRetry}
      />
    );
  }
  if (rows.length === 0) return <>{empty}</>;

  const accountsById = new Map(
    accounts.map((account) => [account.id, account]),
  );

  return (
    <Card padding="sm">
      <div className="space-y-4">
        {groupByDay(rows).map((day) => (
          <div key={day.date}>
            <SectionLabel className="px-2">
              {formatFeedDay(day.date, today)}
            </SectionLabel>
            <ul className="mt-1 space-y-0.5">
              {day.rows.map((row) => (
                <FeedRow
                  key={row.id}
                  row={row}
                  accountsById={accountsById}
                  onOpen={onOpen}
                  onReview={onReview}
                  busy={busyId === row.id}
                  changedLabel={justChanged?.get(row.id)}
                />
              ))}
            </ul>
          </div>
        ))}
      </div>
      {hasMore ? (
        <div className="mt-3 flex justify-center">
          <Button
            variant="ghost"
            size="sm"
            loading={loadingMore}
            onClick={onLoadMore}
          >
            Show more
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

function FeedRow({
  row,
  accountsById,
  onOpen,
  onReview,
  busy,
  changedLabel,
}: {
  row: FinanceTransaction;
  accountsById: Map<string, FinanceAccount>;
  onOpen(transaction: FinanceTransaction): void;
  onReview(transaction: FinanceTransaction): void;
  busy: boolean;
  changedLabel?: string;
}) {
  const needsLook = row.status === "needs_review";
  const title = transactionTitle(row);
  const amount = feedAmount(row);
  const account = row.account_id ? accountsById.get(row.account_id) : undefined;
  const counter = row.counter_account_id
    ? accountsById.get(row.counter_account_id)
    : undefined;
  const tags = row.tags ?? [];

  const subParts: string[] = [];
  if (account) subParts.push(accountLabel(account));
  else if (row.account_name) subParts.push(row.account_name);
  if (row.direction === "transfer" && counter) {
    subParts.push(`→ ${accountLabel(counter)}`);
  }
  if (row.direction === "investment") {
    subParts.push(
      row.counterparty ? `Invested · ${row.counterparty}` : "Invested",
    );
  }
  if (row.direction === "family") {
    subParts.push(row.flow === "in" ? "From family" : "To family");
  }
  if (row.place) subParts.push(row.place);
  const shareLine = shareParts(row);

  return (
    <li
      data-testid={`money-row-${row.id}`}
      className={cn(needsLook && "rounded-md bg-note-cream pb-2")}
    >
      <OptionRow variant="flush" onClick={() => onOpen(row)}>
        <span className="flex w-full items-center gap-3">
          <RowMark row={row} />
          <span className="min-w-0 flex-1">
            <Text
              variant="body"
              tone={row.direction === "transfer" ? "muted" : "primary"}
              className="block truncate"
            >
              {title}
            </Text>
            <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
              {subParts.length > 0 ? (
                <Text variant="muted" className="min-w-0 break-words">
                  {subParts.join(" · ")}
                </Text>
              ) : null}
              {shareLine.length > 0 ? (
                <Text variant="muted" className="min-w-0 max-w-full truncate">
                  {shareLine.join(" · ")}
                </Text>
              ) : null}
              {changedLabel ? <Chip variant="gold">{changedLabel}</Chip> : null}
              {row.cashback ? <Chip variant="neutral">Cashback</Chip> : null}
              {row.head_name && !row.cashback ? (
                <Chip variant="neutral">{row.head_name}</Chip>
              ) : null}
              {tags.map((tag) => (
                <Chip key={tag} variant="outline">
                  #{tag}
                </Chip>
              ))}
            </span>
          </span>
          <Text
            variant="body-strong"
            tone={AMOUNT_TONE[amount.tone]}
            className="shrink-0 whitespace-nowrap tabular-nums"
          >
            {amount.text}
          </Text>
        </span>
      </OptionRow>
      {needsLook ? (
        <div className="pr-2 pl-11">
          <OptionRow
            variant="flush"
            disabled={busy}
            aria-label={`Answer: ${row.review_question ?? "this needs a look"}`}
            onClick={() => onReview(row)}
          >
            <Text variant="body" tone="secondary">
              {row.review_question ?? "This needs a look."}{" "}
              <Text as="span" variant="body" tone="gold">
                {busy ? "Opening…" : "Answer ›"}
              </Text>
            </Text>
          </OptionRow>
        </div>
      ) : null}
    </li>
  );
}

/** The row's leading mark: the Head's initial, or the shape of the movement. */
function RowMark({ row }: { row: FinanceTransaction }) {
  const glyph =
    row.direction === "transfer"
      ? "⇄"
      : row.direction === "investment"
        ? "↗"
        : (row.head_name ?? transactionTitle(row)).charAt(0).toUpperCase();
  const invested = row.direction === "investment";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex h-8 w-8 shrink-0 items-center justify-center rounded-full",
        invested ? "bg-accent-gold-pale" : "bg-bg-chip",
      )}
    >
      <Text
        variant="label"
        tone={invested ? "gold" : "muted"}
        className="font-medium"
      >
        {glyph}
      </Text>
    </span>
  );
}
