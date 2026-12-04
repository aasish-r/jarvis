import type { FocusAppRow, FocusWeek } from "../../types/mental";
import { Card, EmptyState, SectionLabel, Text } from "../../ui";
import { DayBars } from "./DayBars";
import { dayMonth, minutesLabel, signed } from "./format";

/**
 * Tracked use outside every focus block: neutral minutes and opens, per app,
 * against the previous period. Never red, never "distraction", no prompt (AC6).
 */
export function WhereTimeWent({ week }: { week: FocusWeek }) {
  const totals = week.outside_totals;
  const vs = week.period === "week" ? "last week" : "last month";
  const change = (now: number, prev: number, f: (n: number) => string) =>
    signed(now - prev, f) ?? "no change";
  const empty = totals.minutes === 0 && week.outside_apps.length === 0;
  return (
    <Card
      as="section"
      aria-label="Where your time went"
      data-testid="focus-outside"
    >
      <SectionLabel as="h2">Where your time went</SectionLabel>
      <Text variant="muted" className="mt-1 block">
        Tracked apps and sites outside focus blocks. Just measured.
      </Text>
      {empty ? (
        <EmptyState className="mt-2">Nothing tracked outside focus.</EmptyState>
      ) : (
        <>
          <Text variant="body" className="mt-2 block tabular-nums">
            {minutesLabel(totals.minutes)} · {totals.opens} opens (
            {change(totals.minutes, totals.previous_minutes, minutesLabel)} and{" "}
            {change(totals.opens, totals.previous_opens, String)} vs {vs})
          </Text>
          <div className="mt-2 grid gap-3 md:grid-cols-2">
            <DayBars
              days={week.days}
              today={week.today}
              testId="chart-outside-minutes"
              tone="neutral"
              height={110}
              measure={(d) => d.outside_minutes}
              format={minutesLabel}
              title={(d) =>
                `${dayMonth(d.day)}: ${minutesLabel(d.outside_minutes)} outside focus`
              }
              ariaLabel="Minutes a day outside focus"
            />
            <DayBars
              days={week.days}
              today={week.today}
              testId="chart-outside-opens"
              tone="neutral"
              height={110}
              measure={(d) => d.outside_opens}
              title={(d) =>
                `${dayMonth(d.day)}: ${d.outside_opens} opens outside focus`
              }
              ariaLabel="Opens a day outside focus"
            />
          </div>
          <ul className="mt-3 divide-y divide-border-subtle">
            {week.outside_apps.map((app: FocusAppRow) => (
              <li
                key={app.label}
                className="flex items-baseline justify-between gap-3 py-1.5"
              >
                <Text variant="body">{app.label}</Text>
                <Text variant="muted" className="tabular-nums">
                  {minutesLabel(app.minutes)} · {app.opens} opens ·{" "}
                  {change(app.minutes, app.previous_minutes, minutesLabel)}
                </Text>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
