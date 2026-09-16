import { WEEKDAY_LETTER, weekdayIndex } from "../lib/recurrence";
import { Card, Divider, Heading, ProgressBar, Text } from "../ui";
import { useMomentum } from "../hooks/useMomentum";
import { todayLocalIso } from "../lib/dates";

interface Props {
  date?: string;
  /** Momentum needs an authenticated session; the host gates the fetch. */
  enabled?: boolean;
}

export function ShowingUpCard({ date, enabled = true }: Props) {
  const day = date ?? todayLocalIso();
  const { momentum, isLoading, isError } = useMomentum(day, enabled);

  if (isLoading || isError || !momentum) return null;

  const { days_shown_up, window_days, days, series_effort, quiet_week } =
    momentum;

  return (
    <Card padding="lg" data-testid="showing-up-card">
      <Heading variant="section">Showing up</Heading>
      <Text variant="muted" className="mt-1">
        You completed something on {days_shown_up} of the last {window_days}{" "}
        days.
      </Text>

      <div className="mt-4 flex gap-1.5">
        {days.map((entry) => {
          const letter = WEEKDAY_LETTER[weekdayIndex(entry.date)];
          return (
            <span
              key={entry.date}
              aria-label={`${entry.date} ${entry.showed_up ? "showed up" : "quiet"}`}
              className={`flex h-7 w-7 items-center justify-center rounded-sm border text-micro ${
                entry.showed_up
                  ? "border-accent-gold-pale bg-accent-gold-pale text-accent-gold-dark"
                  : "border-border-subtle bg-bg-page text-text-dim"
              }`}
            >
              {letter}
            </span>
          );
        })}
      </div>

      {series_effort.length > 0 && (
        <>
          <Divider className="my-4" />
          <Heading variant="section">Effort this week</Heading>
          <Text variant="muted" className="mt-1">
            Planned vs. done, per recurring slot. Days off are a design choice,
            not an absence.
          </Text>
          <div className="mt-3 space-y-3">
            {series_effort.map((series) => {
              const pct =
                series.planned > 0
                  ? Math.round((series.done / series.planned) * 100)
                  : 0;
              return (
                <div
                  key={series.series_id}
                  className="flex items-center gap-3"
                  data-testid="momentum-series-row"
                >
                  <span className="w-[180px] shrink-0 truncate text-tiny text-text-secondary">
                    {series.title}
                  </span>
                  <ProgressBar
                    value={pct}
                    label={`${series.title} effort`}
                    className="flex-1"
                  />
                  <span className="w-[110px] shrink-0 text-right text-micro text-text-dim">
                    {series.done} of {series.planned}
                    {series.cadence ? ` · ${series.cadence}` : ""}
                  </span>
                </div>
              );
            })}
          </div>
        </>
      )}

      {quiet_week && (
        <>
          <Divider className="my-4" />
          <p className="font-serif text-prose italic text-text-muted">
            Quiet week — that&apos;s allowed too.
          </p>
        </>
      )}
    </Card>
  );
}
