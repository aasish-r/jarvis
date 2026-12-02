import { Card, Heading, Text } from "../../ui";
import type { HealthCardData, HealthFooterLink } from "../../types/healthPage";

/**
 * One card shape for everything on the Health page (#555): title + latest value
 * + ⋯ menu, one sentence, one chart with its range named, a footer.
 *
 * Contract (T1). T7 owns the full render: charts, the ⋯ menu, Day ▾. The Health
 * page (T6) only passes these props, so the two are built in parallel.
 */
export interface HealthCardProps {
  card: HealthCardData;
  /** Pin to top / Hide from the ⋯ menu. Absent for a read-only viewer. */
  onPlace?: (placement: { pinned?: boolean; hidden?: boolean }) => void;
  /** A footer item with a link was chosen (Day ▾, visit brief, goal). */
  onFooterLink?: (link: HealthFooterLink) => void;
}

export function HealthCard({ card }: HealthCardProps) {
  return (
    <Card aria-label={card.title}>
      <Heading variant="section">{card.title}</Heading>
      {card.value ? <Text variant="body">{card.value}</Text> : null}
      {card.sentence ? (
        <Text variant="body" tone="secondary">
          {card.sentence}
        </Text>
      ) : null}
      {card.empty_line ? (
        <Text variant="label" tone="muted">
          {card.empty_line}
        </Text>
      ) : null}
    </Card>
  );
}
