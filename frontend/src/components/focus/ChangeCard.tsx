import type { FocusChange } from "../../types/coaching";
import { Card, EmptyState, SectionLabel, Text } from "../../ui";
import { dayMonth } from "./format";

/** "This week's change": the contract and before-vs-since as counts (AC4). */
export function ChangeCard({ data }: { data: FocusChange | null | undefined }) {
  const change = data?.change ?? null;
  return (
    <Card
      as="section"
      aria-label="This week's change"
      variant="ai"
      data-testid="focus-change"
    >
      <SectionLabel as="h2">This week&apos;s change</SectionLabel>
      {!change || !data ? (
        <EmptyState className="mt-2">
          No change set yet. Pick one in your Weekly review.
        </EmptyState>
      ) : (
        <div className="mt-2 space-y-2">
          <Text variant="prose" tone="primary" className="block">
            {change.behaviour}
          </Text>
          <Text variant="body" className="block">
            {change.if_then}
          </Text>
          <Text variant="muted" className="block">
            On a bad day: {change.bad_day_minimum}
          </Text>
          {data.statement && (
            <Text
              variant="body-strong"
              tone="gold"
              className="block tabular-nums"
              data-testid="focus-change-statement"
            >
              {data.statement}
              {data.started_on ? ` (since ${dayMonth(data.started_on)})` : ""}
            </Text>
          )}
        </div>
      )}
    </Card>
  );
}
