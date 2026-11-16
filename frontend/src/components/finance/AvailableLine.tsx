import { useState } from "react";
import { Card, OptionRow, Text } from "../../ui";
import { formatInr, windowLabel } from "../../lib/money";
import type { FinanceOverview } from "../../types/finance";
import { AvailableBreakdown } from "./AvailableCard";

interface Props {
  overview: FinanceOverview;
}

/**
 * Available until payday as one line. It informs without dominating; the
 * itemised breakdown (the same one the `finance.overview` Pane shows) opens
 * underneath on demand.
 */
export function AvailableLine({ overview }: Props) {
  const [open, setOpen] = useState(false);
  if (!overview.window || !overview.components) return null;
  const negative = overview.available_minor < 0;

  return (
    <Card data-testid="money-available" padding="sm">
      <OptionRow
        variant="flush"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="flex w-full items-baseline justify-between gap-3">
          <Text variant="body">Available {windowLabel(overview.window)}</Text>
          <span className="flex items-baseline gap-2">
            <Text
              variant="body-strong"
              tone={negative ? "danger" : "primary"}
              className="font-medium tabular-nums"
            >
              {formatInr(overview.available_minor)}
            </Text>
            <Text variant="dim" aria-hidden="true">
              {open ? "▴" : "▾"}
            </Text>
          </span>
        </span>
      </OptionRow>
      {open ? (
        <AvailableBreakdown overview={overview} className="px-2 pb-2 pt-3" />
      ) : null}
    </Card>
  );
}
