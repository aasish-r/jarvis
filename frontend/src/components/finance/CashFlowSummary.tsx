import { Card, SectionLabel, Text } from "../../ui";
import { formatInr } from "../../lib/money";
import type { FinanceMonth } from "../../types/finance";

interface Props {
  month: FinanceMonth;
}

/**
 * The month at a glance: what was spent (My share), invested, came in, and
 * moved between the owner's own accounts — the last one muted, since it is
 * neither spending nor income.
 */
export function CashFlowSummary({ month }: Props) {
  const platforms = month.invested_by_platform ?? [];
  const tiles = [
    {
      testId: "money-spent",
      label: "Spent",
      value: month.spent_minor,
      caption: "your share",
      tone: "text-text-primary",
    },
    {
      testId: "money-invested",
      label: "Invested",
      value: month.invested_minor,
      caption:
        platforms
          .slice(0, 2)
          .map((platform) => platform.platform)
          .join(" · ") || "nothing yet",
      tone: "text-accent-gold-dark",
    },
    {
      testId: "money-came-in",
      label: "Came in",
      value: month.income_minor,
      caption: "salary, interest",
      tone: "text-text-primary",
    },
    {
      testId: "money-moved",
      label: "Moved between yours",
      value: month.moved_minor,
      caption: "not spending",
      tone: "text-text-dim",
    },
  ];

  return (
    <div
      data-testid="money-cashflow"
      className="grid grid-cols-2 gap-3 lg:grid-cols-4"
    >
      {tiles.map((tile) => (
        <Card key={tile.testId} data-testid={tile.testId} padding="md">
          <SectionLabel>{tile.label}</SectionLabel>
          <div
            className={`mt-1 font-serif text-hero tracking-heading tabular-nums ${tile.tone}`}
          >
            {formatInr(tile.value)}
          </div>
          <Text variant="dim" className="mt-0.5 block truncate">
            {tile.caption}
          </Text>
        </Card>
      ))}
    </div>
  );
}
