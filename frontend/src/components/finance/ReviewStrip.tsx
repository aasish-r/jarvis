import { useState } from "react";
import { Button, Card, Chip, SectionLabel, Select, Text } from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceHead, FinanceTransaction } from "../../types/finance";
import { needsReview } from "../../types/finance";

interface Props {
  transactions: FinanceTransaction[];
  heads: FinanceHead[];
  onAssign: (transaction: FinanceTransaction, headId: string) => void;
  busyId?: string | null;
}

/**
 * The review strip: captured or unsorted expenses get one row each and a
 * one-action Head assignment. It is absent when nothing needs the owner.
 */
export function ReviewStrip({ transactions, heads, onAssign, busyId }: Props) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  const rows = transactions.filter(needsReview);

  if (rows.length === 0) return null;

  return (
    <Card data-testid="finance-review" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Review</SectionLabel>
        <Text variant="dim">{rows.length} to look at</Text>
      </div>
      <ul className="mt-3 space-y-3">
        {rows.map((transaction) => {
          const choice = selected[transaction.id] ?? "";
          const merchant = transaction.merchant ?? "Unknown payee";
          return (
            <li
              key={transaction.id}
              data-testid={`finance-review-${transaction.id}`}
              className="flex flex-wrap items-center gap-2 rounded-md border border-border-subtle bg-bg-page px-3 py-2"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline gap-2">
                  <Text variant="body-strong" className="truncate">
                    {merchant}
                  </Text>
                  <Text variant="body" className="tabular-nums">
                    {formatInr(transaction.my_share_minor)}
                  </Text>
                </div>
                <div className="mt-0.5 flex items-center gap-2">
                  <Chip variant="neutral">
                    {transaction.status === "needs_review"
                      ? "Needs review"
                      : "Not sorted"}
                  </Chip>
                  <Text variant="dim">
                    {formatShortDate(transaction.occurred_on)} ·{" "}
                    {transaction.source}
                  </Text>
                </div>
              </div>
              <Select
                aria-label={`Head for ${merchant}`}
                className="w-36"
                value={choice}
                onChange={(event) =>
                  setSelected((current) => ({
                    ...current,
                    [transaction.id]: event.target.value,
                  }))
                }
              >
                <option value="">Choose a Head</option>
                {heads.map((head) => (
                  <option key={head.id} value={head.id}>
                    {head.name}
                  </option>
                ))}
              </Select>
              <Button
                size="sm"
                variant="ghost"
                disabled={!choice || busyId === transaction.id}
                loading={busyId === transaction.id}
                onClick={() => onAssign(transaction, choice)}
              >
                Keep
              </Button>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
