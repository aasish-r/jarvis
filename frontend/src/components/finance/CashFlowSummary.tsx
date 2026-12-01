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
 * of these; Spent says quietly how much is waiting, one tap from answering —
 * as a "probably +" estimate when most of it is likely real spending (#526),
 * still the one button and never styled or summed as Spent.
 * Invested carries one line for what is held as of the last CAS statement,
 * which opens the holdings list — it is not money moved this month. Family
 * money (neither spending nor income) is one quiet full-width line under the
 * tiles, sent and received side by side, and only in a month that has any.
 */
export function CashFlowSummary({
  month,
  onShowWaiting,
  holdings,
  onShowHoldings,
}: Props) {
  const platforms = month.invested_by_platform ?? [];
  const waitingMinor = month.needs_review_minor ?? 0;
  const probablyMinor = month.probably_spending_minor ?? 0;
  const familySent = month.family_sent_minor ?? 0;
  const familyReceived = month.family_received_minor ?? 0;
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
      className="grid grid-cols-2 gap-3 @2xl:grid-cols-4"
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
          {tile.testId === "money-spent" &&
          (probablyMinor > 0 || waitingMinor > 0) ? (
            <Button
              variant="text"
              size="sm"
              className="mt-1"
              data-testid={probablyMinor > 0 ? "money-probably" : undefined}
              title={
                probablyMinor > 0
                  ? "An estimate of waiting payments that are most likely spending; not part of Spent"
                  : undefined
              }
              onClick={onShowWaiting}
            >
              {probablyMinor > 0
                ? `probably + ${formatInr(probablyMinor)} waiting on you`
                : `+ ${formatInr(waitingMinor)} waiting on you`}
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
      {familySent > 0 || familyReceived > 0 ? (
        <div
          data-testid="money-family"
          className="col-span-2 flex flex-wrap items-baseline gap-x-2 px-1 @2xl:col-span-4"
        >
          <SectionLabel as="span">Family</SectionLabel>
          <Text variant="body-strong" tone="secondary" className="tabular-nums">
            {`${formatInr(familySent)} sent · ${formatInr(familyReceived)} received`}
          </Text>
          <Text variant="dim">not spending or income</Text>
        </div>
      ) : null}
    </div>
  );
}
