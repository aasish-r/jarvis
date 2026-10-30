import {
  Button,
  Card,
  Chip,
  EmptyState,
  Input,
  SectionLabel,
  Select,
  Text,
} from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type {
  FinanceHead,
  FinanceTransaction,
  FinanceTransactionFilters,
} from "../../types/finance";

interface Props {
  transactions: FinanceTransaction[];
  totalMinor: number;
  heads: FinanceHead[];
  filters: FinanceTransactionFilters;
  onFiltersChange(next: Partial<FinanceTransactionFilters>): void;
  onEdit(transaction: FinanceTransaction): void;
  onDelete(transaction: FinanceTransaction): void;
  loading?: boolean;
}

/** Recent expenses with the filters the owner actually uses. */
export function ExpensesCard({
  transactions,
  totalMinor,
  heads,
  filters,
  onFiltersChange,
  onEdit,
  onDelete,
  loading,
}: Props) {
  const hasFilters = Boolean(
    filters.head_id ||
    filters.one_off !== undefined ||
    filters.query ||
    filters.date_from ||
    filters.date_to,
  );

  return (
    <Card data-testid="finance-expenses" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Recent expenses</SectionLabel>
        <Text variant="dim">
          {transactions.length} shown · {formatInr(totalMinor)} net
        </Text>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Select
          aria-label="Filter by Head"
          value={filters.head_id ?? ""}
          onChange={(event) =>
            onFiltersChange({ head_id: event.target.value || undefined })
          }
        >
          <option value="">All Heads</option>
          {heads.map((head) => (
            <option key={head.id} value={head.id}>
              {head.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Filter by one-off"
          value={
            filters.one_off === undefined
              ? ""
              : filters.one_off
                ? "true"
                : "false"
          }
          onChange={(event) =>
            onFiltersChange({
              one_off:
                event.target.value === ""
                  ? undefined
                  : event.target.value === "true",
            })
          }
        >
          <option value="">All spends</option>
          <option value="false">Regular only</option>
          <option value="true">One-off only</option>
        </Select>
        <Input
          aria-label="Search expenses"
          placeholder="Search merchant or note"
          value={filters.query ?? ""}
          onChange={(event) =>
            onFiltersChange({ query: event.target.value || undefined })
          }
        />
        <Input
          aria-label="Expenses from date"
          type="date"
          value={filters.date_from ?? ""}
          onChange={(event) =>
            onFiltersChange({ date_from: event.target.value || undefined })
          }
        />
        <Input
          aria-label="Expenses to date"
          type="date"
          value={filters.date_to ?? ""}
          onChange={(event) =>
            onFiltersChange({ date_to: event.target.value || undefined })
          }
        />
        {hasFilters ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() =>
              onFiltersChange({
                head_id: undefined,
                one_off: undefined,
                query: undefined,
                date_from: undefined,
                date_to: undefined,
              })
            }
          >
            Clear filters
          </Button>
        ) : null}
      </div>

      {loading ? (
        <Text variant="dim" className="mt-4">
          Loading expenses…
        </Text>
      ) : transactions.length === 0 ? (
        <EmptyState className="mt-4">
          {hasFilters ? "No expenses match those filters." : "No expenses yet."}
        </EmptyState>
      ) : (
        <ul className="mt-3 divide-y divide-border-subtle">
          {transactions.map((transaction) => {
            const split =
              transaction.my_share_minor !== transaction.amount_minor;
            const merchant = transaction.merchant ?? "Unnamed expense";
            return (
              <li
                key={transaction.id}
                data-testid={`finance-expense-${transaction.id}`}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5"
              >
                <Text variant="dim" className="w-12 shrink-0">
                  {formatShortDate(transaction.occurred_on)}
                </Text>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Text variant="body-strong" className="truncate">
                      {merchant}
                    </Text>
                    {transaction.head_name ? (
                      <Chip variant="neutral">{transaction.head_name}</Chip>
                    ) : (
                      <Chip variant="gold">Not sorted</Chip>
                    )}
                    {transaction.one_off ? (
                      <Chip variant="outline" micro>
                        One-off
                      </Chip>
                    ) : null}
                    {transaction.direction !== "expense" ? (
                      <Chip variant="outline" micro>
                        {transaction.direction}
                      </Chip>
                    ) : null}
                  </div>
                  {transaction.note ? (
                    <Text variant="dim" className="mt-0.5 block truncate">
                      {transaction.note}
                    </Text>
                  ) : null}
                </div>
                <div className="text-right">
                  <Text variant="body-strong" className="block tabular-nums">
                    {formatInr(transaction.my_share_minor)}
                  </Text>
                  {split ? (
                    <Text variant="dim" className="block tabular-nums">
                      of {formatInr(transaction.amount_minor)}
                    </Text>
                  ) : null}
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    variant="text"
                    size="sm"
                    onClick={() => onEdit(transaction)}
                    aria-label={`Edit ${merchant}`}
                  >
                    Edit
                  </Button>
                  <Button
                    variant="danger-text"
                    size="sm"
                    onClick={() => onDelete(transaction)}
                    aria-label={`Delete ${merchant}`}
                  >
                    Delete
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
