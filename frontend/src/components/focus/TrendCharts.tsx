import type { FocusWeek } from "../../types/mental";
import { Card, SectionLabel, Text } from "../../ui";
import { DayBars } from "./DayBars";
import { dayMonth, minutesLabel } from "./format";

/** Three charts, one measure each, over the same day columns. */
export function TrendCharts({
  week,
  changeStart,
}: {
  week: FocusWeek;
  changeStart: string | null;
}) {
  const targetMin = week.figures.target_minutes;
  const common = { days: week.days, today: week.today, changeStart };
  return (
    <div className="space-y-3" data-testid="focus-trends">
      <Card as="section" aria-label="Focused time">
        <SectionLabel as="h2">Focused time</SectionLabel>
        <DayBars
          {...common}
          testId="chart-focused"
          tone="gold"
          measure={(d) => d.focused_min}
          format={minutesLabel}
          target={
            targetMin
              ? {
                  minutes: targetMin,
                  label: `Target ${minutesLabel(targetMin)}`,
                }
              : null
          }
          title={(d) =>
            `${dayMonth(d.day)}: ${minutesLabel(d.focused_min)} focused of ${minutesLabel(d.planned_min)} planned`
          }
          ariaLabel="Focused time a day"
        />
      </Card>
      <Card as="section" aria-label="Distraction during focus">
        <SectionLabel as="h2">Distraction during focus</SectionLabel>
        <Text variant="muted" className="mt-1 block">
          Tracked apps and sites opened inside a focus block.
        </Text>
        <div className="mt-2 grid gap-3 md:grid-cols-2">
          <div>
            <Text variant="label">Opens a day</Text>
            <DayBars
              {...common}
              testId="chart-opens"
              tone="red"
              height={110}
              measure={(d) => d.in_focus_opens}
              title={(d) =>
                `${dayMonth(d.day)}: ${d.in_focus_opens} opens during focus`
              }
              ariaLabel="Distraction opens a day during focus"
            />
          </div>
          <div>
            <Text variant="label">Minutes a day</Text>
            <DayBars
              {...common}
              testId="chart-minutes"
              tone="red"
              height={110}
              measure={(d) => d.in_focus_minutes}
              format={minutesLabel}
              title={(d) =>
                `${dayMonth(d.day)}: ${minutesLabel(d.in_focus_minutes)} during focus`
              }
              ariaLabel="Distraction minutes a day during focus"
            />
          </div>
        </div>
      </Card>
    </div>
  );
}
