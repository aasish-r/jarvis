import type { FocusTarget } from "../../types/mental";
import { Button, Card, SectionLabel, Text } from "../../ui";
import { minutesLabel } from "./format";

/** The Memory-rule target, with a 15-minute offer the owner accepts (AC14). */
export function TargetStrip({
  target,
  busy,
  onAccept,
}: {
  target: FocusTarget;
  busy: boolean;
  onAccept(): void;
}) {
  const offer = target.offer;
  return (
    <Card
      as="section"
      aria-label="Target"
      padding="sm"
      data-testid="focus-target"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <SectionLabel as="h2">Target</SectionLabel>
          <Text variant="body" className="block tabular-nums">
            {target.minutes
              ? `${minutesLabel(target.minutes)} of focus a day`
              : "No focus target set. Tell Jarvis one and it becomes a rule."}
          </Text>
        </div>
        {offer && (
          <div className="flex flex-wrap items-center gap-3">
            <Text variant="muted">{offer.statement}</Text>
            <Button variant="gold" size="sm" loading={busy} onClick={onAccept}>
              {offer.direction === "raise" ? "Raise" : "Step down"} to{" "}
              {minutesLabel(offer.to_minutes)}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
