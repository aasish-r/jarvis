import {
  Button,
  Card,
  Heading,
  SectionLabel,
  Text,
  type TextTone,
} from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceHoldings, FinanceMonth } from "../../types/finance";

interface Props {
  month: FinanceMonth;
  /** Opens the "Needs a look" feed filter. */
  onShowWaiting(): void;
  /** What the last CAS statements say is held (#359); absent until one is read. */
  holdings?: FinanceHoldings | null;
  /** Opens the holdings list. */
  onShowHoldings?(): void;
}

/**
 * The month at a glance: what was spent (My share), invested, came in, and
 * moved between the owner's own accounts — the last one muted, since it is
 * neither spending nor income. Rows still waiting on the owner count in none
 * of these; Spent says quietly how much is waiting, one tap from answering.
 * Invested carries one line for what is held as of the last CAS statement,
 * which opens the holdings list — it is not money moved this month.
 */
export function CashFlowSummary({
  month,
  onShowWaiting,
  holdings,
  onShowHoldings,
}: Props) {
  const platforms = month.invested_by_platform ?? [];
  const waitingMinor = month.needs_review_minor ?? 0;
  const tiles: {
    testId: string;
    label: string;
    value: number;
    caption: string;
    tone: TextTone;
  }[] = [
    {
      testId: "money-spent",
      label: "Spent",
      value: month.spent_minor,
      caption: "your share",
      tone: "primary",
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
      tone: "gold",
    },
    {
      testId: "money-came-in",
      label: "Came in",
      value: month.income_minor,
      caption: "salary, interest",
      tone: "primary",
    },
    {
      testId: "money-moved",
      label: "Moved between yours",
      value: month.moved_minor,
      caption: "not spending",
      tone: "dim",
    },
  ];

  return (
    <div
      data-testid="money-cashflow"
      className="grid grid-cols-2 gap-3 md:grid-cols-4"
    >
      {tiles.map((tile) => (
        <Card key={tile.testId} data-testid={tile.testId} padding="md">
          <SectionLabel>{tile.label}</SectionLabel>
          <Heading
            as="div"
            variant="hero"
            tone={tile.tone}
            className="mt-1 tabular-nums"
          >
            {formatInr(tile.value)}
          </Heading>
          <Text variant="dim" className="mt-0.5 block truncate">
            {tile.caption}
          </Text>
          {tile.testId === "money-spent" && waitingMinor > 0 ? (
            <Button
              variant="text"
              size="sm"
              className="mt-1"
              onClick={onShowWaiting}
            >
              {`+ ${formatInr(waitingMinor)} waiting on you`}
            </Button>
          ) : null}
          {tile.testId === "money-invested" && holdings?.as_of ? (
            <Button
              variant="text"
              size="sm"
              className="mt-1"
              data-testid="money-holdings-line"
              onClick={onShowHoldings}
            >
              {`Holdings · ${formatInr(holdings.total_value_minor)} as of ${formatShortDate(holdings.as_of)}`}
            </Button>
          ) : null}
        </Card>
      ))}
    </div>
  );
}
