import type { HealthConnectRail, HealthTimelineItem } from "../types/health";

type Span = {
  start_date: string;
  end_date: string | null;
  kind: "recorded" | "estimated";
};
const day = (value: string) => Date.parse(`${value}T00:00:00Z`) / 86_400_000;
const labelDays = (value: number) => `${value} day${value === 1 ? "" : "s"}`;

function geometry(span: Span, dateFrom: string, dateTo: string) {
  const first = day(dateFrom);
  const last = day(dateTo);
  const start = Math.max(first, day(span.start_date));
  const end = Math.min(last, day(span.end_date ?? span.start_date));
  if (end < first || start > last) return null;
  const range = Math.max(1, last - first);
  return {
    top: `${(((start - first) / range) * 100).toFixed(1)}%`,
    height: `${(((end - start) / range) * 100).toFixed(1)}%`,
  };
}

function cue(item: HealthTimelineItem, spans: Span[]) {
  const itemStart = day(item.start_date);
  const itemEnd = day(item.end_date ?? item.start_date);
  if (
    spans.some(
      (span) =>
        itemStart <= day(span.end_date ?? span.start_date) &&
        itemEnd >= day(span.start_date),
    )
  )
    return null;
  const nearest = spans.reduce(
    (best, span) => {
      const spanStart = day(span.start_date);
      const spanEnd = day(span.end_date ?? span.start_date);
      const distance =
        itemStart < spanStart ? spanStart - itemStart : itemStart - spanEnd;
      return distance < best.distance ? { span, distance } : best;
    },
    { span: spans[0], distance: Number.POSITIVE_INFINITY },
  );
  if (!nearest.span) return null;
  return `${labelDays(nearest.distance)} ${itemStart < day(nearest.span.start_date) ? "before" : "after"} ${nearest.span.kind} period`;
}

export function HealthCycleRail({
  rail,
  items,
  isError,
  dateFrom,
  dateTo,
}: {
  rail?: HealthConnectRail;
  items: HealthTimelineItem[];
  isError: boolean;
  dateFrom: string;
  dateTo: string;
}) {
  if (isError)
    return (
      <aside
        data-testid="cycle-rail"
        className="border-t border-border-subtle pt-4 lg:border-l lg:border-t-0 lg:pl-5"
      >
        <h2 className="text-xs font-medium uppercase tracking-label text-text-muted">
          Cycle context
        </h2>
        <p className="mt-3 text-sm text-text-muted">
          Cycle context could not be refreshed. Try again later.
        </p>
      </aside>
    );
  if (!rail) return null;
  const spans: Span[] = [
    ...rail.recorded.map((span) => ({ ...span, kind: "recorded" as const })),
    ...(rail.estimate
      ? [{ ...rail.estimate, kind: "estimated" as const }]
      : []),
  ];
  return (
    <aside
      data-testid="cycle-rail"
      className="self-stretch border-t border-border-subtle pt-4 lg:border-l lg:border-t-0 lg:pl-5"
    >
      <h2 className="text-xs font-medium uppercase tracking-label text-text-muted">
        Cycle context
      </h2>
      <div
        data-testid="cycle-rail-canvas"
        className="relative mt-4 min-h-[20rem] text-sm text-text-secondary lg:min-h-full"
      >
        {!spans.length ? (
          <p className="text-text-muted">
            Connect Health Connect for cycle context.
          </p>
        ) : (
          <>
            {spans.map((span) => {
              const position = geometry(span, dateFrom, dateTo);
              return (
                position && (
                  <div
                    key={`${span.kind}-${span.start_date}`}
                    data-testid={`${span.kind === "estimated" ? "estimate" : span.kind}-${span.start_date}`}
                    className={`absolute left-0 border-l-2 pl-3 ${span.kind === "estimated" ? "border-dashed border-accent-red" : "border-accent-red"}`}
                    style={position}
                  >
                    <p>
                      {span.kind === "estimated"
                        ? span.end_date
                          ? `Estimated ${span.start_date} – ${span.end_date}`
                          : `Expected start ${span.start_date}`
                        : `Recorded ${span.start_date}${span.end_date ? ` – ${span.end_date}` : ""}`}
                    </p>
                    {span.kind === "estimated" && (
                      <>
                        <p className="mt-1 text-text-muted">
                          Estimated from recorded history
                        </p>
                        {rail.estimate?.late_days ? (
                          <p className="mt-1 text-text-muted">
                            Estimated start passed by {rail.estimate.late_days}{" "}
                            days
                          </p>
                        ) : null}
                      </>
                    )}
                  </div>
                )
              );
            })}
            {items.map((item) => {
              const text = cue(item, spans);
              const position = geometry(
                {
                  start_date: item.start_date,
                  end_date: item.start_date,
                  kind: "recorded",
                },
                dateFrom,
                dateTo,
              );
              return (
                text &&
                position && (
                  <p
                    key={item.occurrence_id}
                    data-testid={`cue-${item.occurrence_id}`}
                    className="absolute left-0 border-l-2 border-accent-gold pl-3 text-text-muted"
                    style={{ top: position.top }}
                  >
                    {text}
                  </p>
                )
              );
            })}
          </>
        )}
      </div>
    </aside>
  );
}
