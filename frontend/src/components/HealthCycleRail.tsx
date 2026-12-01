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
    offset: ((start - first) / range) * 100,
    size: ((end - start) / range) * 100,
  };
}

function spanLabel(span: Span) {
  return span.kind === "estimated"
    ? span.end_date
      ? `Estimated ${span.start_date} – ${span.end_date}`
      : `Expected start ${span.start_date}`
    : `Recorded ${span.start_date}${span.end_date ? ` – ${span.end_date}` : ""}`;
}

function cycleSpans(rail: HealthConnectRail): Span[] {
  return [
    ...rail.recorded.map((span) => ({ ...span, kind: "recorded" as const })),
    ...(rail.estimate
      ? [{ ...rail.estimate, kind: "estimated" as const }]
      : []),
  ];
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
        className="hidden border-l border-border-subtle pl-5 @4xl:block"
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
  const spans = cycleSpans(rail);
  return (
    <aside
      data-testid="cycle-rail"
      className="hidden self-stretch border-l border-border-subtle pl-5 @4xl:block"
    >
      <h2 className="text-xs font-medium uppercase tracking-label text-text-muted">
        Cycle context
      </h2>
      <div
        data-testid="cycle-rail-canvas"
        className="relative mt-4 min-h-[20rem] text-sm text-text-secondary @4xl:min-h-full"
      >
        {!spans.length ? (
          <p className="text-text-muted">
            Connect Health Connect for cycle context.
          </p>
        ) : (
          <>
            {spans.map((span) => {
              const g = geometry(span, dateFrom, dateTo);
              const position = g && {
                top: `${g.offset.toFixed(1)}%`,
                height: `${g.size.toFixed(1)}%`,
              };
              return (
                position && (
                  <div
                    key={`${span.kind}-${span.start_date}`}
                    data-testid={`${span.kind === "estimated" ? "estimate" : span.kind}-${span.start_date}`}
                    className={`absolute left-0 border-l-2 pl-3 ${span.kind === "estimated" ? "border-dashed border-accent-red" : "border-accent-red"}`}
                    style={position}
                  >
                    <p>{spanLabel(span)}</p>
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
              const g = geometry(
                {
                  start_date: item.start_date,
                  end_date: item.start_date,
                  kind: "recorded",
                },
                dateFrom,
                dateTo,
              );
              const position = g && { top: `${g.offset.toFixed(1)}%` };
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

export function HealthCycleStrip({
  rail,
  isError,
  dateFrom,
  dateTo,
}: {
  rail?: HealthConnectRail;
  isError: boolean;
  dateFrom: string;
  dateTo: string;
}) {
  if (!isError && !rail) return null;
  const spans = rail ? cycleSpans(rail) : [];
  const placed = spans.flatMap((span) => {
    const g = geometry(span, dateFrom, dateTo);
    return g ? [{ span, g }] : [];
  });
  return (
    <section
      data-testid="cycle-strip"
      className="rounded-lg border border-border-subtle bg-bg-card p-4 @4xl:hidden"
    >
      <h2 className="text-xs font-medium uppercase tracking-label text-text-muted">
        Cycle context
      </h2>
      {isError ? (
        <p className="mt-3 text-sm text-text-muted">
          Cycle context could not be refreshed. Try again later.
        </p>
      ) : !spans.length ? (
        <p className="mt-3 text-sm text-text-muted">
          Connect Health Connect for cycle context.
        </p>
      ) : (
        <>
          <div className="relative mt-3 h-4 rounded-full bg-bg-chip">
            {placed.map(({ span, g }) => (
              <div
                key={`${span.kind}-${span.start_date}`}
                data-testid={`cycle-strip-${span.kind}-${span.start_date}`}
                className={`absolute inset-y-0 border-2 border-accent-red ${span.kind === "estimated" ? "border-dashed" : ""}`}
                style={{
                  left: `${g.offset.toFixed(1)}%`,
                  width: `${g.size.toFixed(1)}%`,
                  minWidth: "0.25rem",
                }}
              />
            ))}
          </div>
          <div className="mt-2 flex flex-wrap justify-between gap-x-4 gap-y-1 text-sm text-text-secondary">
            <span className="text-text-muted">{dateFrom}</span>
            {placed.map(({ span }) => (
              <span key={`${span.kind}-${span.start_date}`}>
                {spanLabel(span)}
              </span>
            ))}
            {rail?.estimate?.late_days ? (
              <span className="text-text-muted">
                Estimated start passed by {rail.estimate.late_days} days
              </span>
            ) : null}
            <span className="text-text-muted">{dateTo}</span>
          </div>
        </>
      )}
    </section>
  );
}
