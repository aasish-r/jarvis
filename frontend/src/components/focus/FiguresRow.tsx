import type {
  FocusFigure,
  FocusFigures,
  FocusPeriod,
} from "../../types/mental";
import { Card, SectionLabel, Text } from "../../ui";
import { minutesLabel, signed } from "./format";

function Figure({
  label,
  value,
  sub,
  testId,
}: {
  label: string;
  value: string;
  sub: string;
  testId: string;
}) {
  return (
    <Card padding="sm" data-testid={testId}>
      <SectionLabel>{label}</SectionLabel>
      <div className="mt-1 font-serif text-hero tabular-nums text-text-primary">
        {value}
      </div>
      <Text variant="muted" className="block tabular-nums">
        {sub}
      </Text>
    </Card>
  );
}

/** Five figures, each against the previous period over the same days (AC3). */
export function FiguresRow({
  figures,
  period,
}: {
  figures: FocusFigures;
  period: FocusPeriod;
}) {
  const vs = period === "week" ? "last week" : "last month";
  const against = (
    f: FocusFigure,
    format: (n: number) => string = (n) => String(n),
  ) => {
    const change = signed(f.change, format);
    return change ? `${change} vs ${vs}` : `No ${vs} to compare`;
  };
  const num = (v: number | null, format = (n: number) => String(n)) =>
    v === null ? "—" : format(v);
  const ft = figures.follow_through;
  const rating = (n: number) => n.toFixed(1);
  return (
    <div
      className="grid grid-cols-2 gap-3 md:grid-cols-5"
      data-testid="focus-figures"
    >
      <Figure
        testId="figure-focused"
        label="Focused time"
        value={num(figures.focused_minutes.value, minutesLabel)}
        sub={
          figures.target_minutes
            ? `of ${minutesLabel(figures.target_minutes)} a day · ${against(figures.focused_minutes, minutesLabel)}`
            : against(figures.focused_minutes, minutesLabel)
        }
      />
      <Figure
        testId="figure-days-hit"
        label="Days target hit"
        value={
          figures.target_days
            ? `${num(figures.target_days_hit.value)} of ${figures.target_days}`
            : "—"
        }
        sub={
          figures.target_days
            ? against(figures.target_days_hit)
            : "No target set"
        }
      />
      <Figure
        testId="figure-opens"
        label="Opens during focus"
        value={num(figures.in_focus_opens.value)}
        sub={against(figures.in_focus_opens)}
      />
      <Figure
        testId="figure-follow-through"
        label="Follow-through"
        value={`${ft.done} done · ${ft.dropped} dropped`}
        sub={`Before: ${ft.previous_done} done · ${ft.previous_dropped} dropped`}
      />
      <Figure
        testId="figure-rating"
        label="Check-in focus"
        value={num(figures.avg_focus_rating.value, rating)}
        sub={against(figures.avg_focus_rating, rating)}
      />
    </div>
  );
}
