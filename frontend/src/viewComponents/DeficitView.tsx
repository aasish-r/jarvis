import { Card, Heading, SectionLabel, Text } from "../ui";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitSummary } from "../types/fitness";
import type { ViewComponentProps } from "./registry";

export interface DeficitPayload extends Record<string, unknown> {
  window?: string;
  summary?: DeficitSummary;
}

export function DeficitView({ payload }: ViewComponentProps<DeficitPayload>) {
  const summary = payload.summary;
  if (!summary) return null;
  const display = buildDeficitSummary(summary);

  return (
    <Card data-testid="deficit-view" padding="md" className="space-y-3">
      <SectionLabel>
        Calorie deficit · last {payload.window ?? "7d"}
      </SectionLabel>
      {display.empty ? (
        <Text as="p" variant="dim">
          Your deficit will appear after you log or skip breakfast, lunch, and
          dinner.
        </Text>
      ) : (
        <>
          <div>
            <Heading variant="hero">{display.hero}</Heading>
            <Text as="p" variant="muted">
              {display.subtitle}, based on fully tracked days.
            </Text>
          </div>
          <div className="flex gap-6 border-t border-border-subtle pt-3">
            <div>
              <Text as="p" variant="label">
                From eating less
              </Text>
              <Text as="p" variant="body">
                {Math.round(summary.from_diet).toLocaleString()} kcal
              </Text>
            </div>
            <div>
              <Text as="p" variant="label">
                From activity
              </Text>
              <Text as="p" variant="body">
                {Math.round(summary.from_workouts).toLocaleString()} kcal
              </Text>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}
