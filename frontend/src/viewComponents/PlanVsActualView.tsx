import type { PlanVsActual } from "../types/coaching";
import { Card, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";

export interface PlanVsActualPayload extends Record<string, unknown> {
  plan_vs_actual?: PlanVsActual;
}

/**
 * Plan vs actual (#182). Two honest numbers: minutes planned, and minutes the
 * calendar was busy inside them. It never claims focus, attention or
 * productivity — the measurement does not exist, and inventing it would make
 * the coach a liar.
 */
export function PlanVsActualView({
  payload,
}: ViewComponentProps<PlanVsActualPayload>) {
  const plan = payload.plan_vs_actual;
  if (!plan) return null;

  return (
    <Card
      padding="md"
      data-testid="coaching-plan-vs-actual"
      className="space-y-3"
    >
      <SectionLabel>Plan vs actual</SectionLabel>
      <Text as="p" variant="body-strong">
        {plan.label}
      </Text>
      <div className="border-t border-border-subtle pt-2">
        {plan.items.length === 0 ? (
          <Text as="p" variant="dim">
            Nothing was planned for this day.
          </Text>
        ) : (
          plan.items.map((item) => (
            <div
              key={item.title}
              className="flex items-baseline justify-between gap-3 py-1"
            >
              <Text as="span" variant="body">
                {item.title}
              </Text>
              <Text as="span" variant="muted">
                {item.away_minutes} of {item.planned_minutes} min
              </Text>
            </div>
          ))
        )}
      </div>
      <Text as="p" variant="dim">
        Away minutes are measured from your calendar, not from what you did.
      </Text>
    </Card>
  );
}
