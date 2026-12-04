import { useState } from "react";
import { Card, OptionRow, Text } from "../../ui";
import { formatInr, untilPaydayLabel } from "../../lib/money";
import type { FinanceOverview } from "../../types/finance";
import { AvailableBreakdown } from "./AvailableCard";

interface Props {
  overview: FinanceOverview;
}

/**
 * Available as one line, the first figure under the Money header: "Until
 * payday 29 Dec ₹X → After salary ₹Y". The running sum (the same one the
 * `finance.overview` Pane shows) opens underneath on demand.
 */
export function AvailableLine({ overview }: Props) {
  const [open, setOpen] = useState(false);
  if (!overview.window || !overview.components) return null;
  const negative = overview.available_minor < 0;
  const afterSalary = overview.after_salary ?? null;

  return (
    <Card data-testid="money-available" padding="sm">
      <OptionRow
        variant="flush"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="flex w-full items-baseline justify-between gap-3">
          <span className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
            <Text variant="body">{untilPaydayLabel(overview.window)}</Text>
            <Text
              variant="body-strong"
              tone={negative ? "danger" : "primary"}
              className="font-medium tabular-nums"
              data-testid="money-available-until"
            >
              {formatInr(overview.available_minor)}
            </Text>
            {afterSalary ? (
              <>
                <Text variant="dim" aria-hidden="true">
                  →
                </Text>
                <Text variant="body">After salary</Text>
                {afterSalary.available_minor === null ? (
                  <Text variant="dim" data-testid="money-available-after">
                    waiting for your first payday
                  </Text>
                ) : (
                  <Text
                    variant="body-strong"
                    tone={
                      afterSalary.available_minor < 0 ? "danger" : "primary"
                    }
                    className="font-medium tabular-nums"
                    data-testid="money-available-after"
                  >
                    {formatInr(afterSalary.available_minor)}
                  </Text>
                )}
              </>
            ) : null}
          </span>
          <Text variant="dim" aria-hidden="true">
            {open ? "▴" : "▾"}
          </Text>
        </span>
      </OptionRow>
      {open ? (
        <AvailableBreakdown overview={overview} className="px-2 pb-2 pt-3" />
      ) : null}
    </Card>
  );
}
