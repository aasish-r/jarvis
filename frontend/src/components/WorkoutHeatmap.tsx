import { useMemo, useState } from "react";
import type { HeatmapDay } from "../types/api";
import { useWorkoutHeatmap } from "../hooks/useWorkoutHeatmap";

const CELL = 12;
const GAP = 3;
const LEFT_PAD = 24; // room for day-of-week labels (M/W/F)
const TOP_PAD = 16; // room for month labels

const MONTH_NAMES = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

type Bucket = 0 | 1 | 2 | 3;

function bucketFor(min: number): Bucket {
  if (min <= 0) return 0;
  if (min < 20) return 1;
  if (min < 45) return 2;
  return 3;
}

const BUCKET_FILL: Record<Bucket, string> = {
  0: "var(--color-bg-chip)",
  1: "color-mix(in srgb, var(--color-accent-gold) 30%, var(--color-bg-chip))",
  2: "color-mix(in srgb, var(--color-accent-gold) 65%, white)",
  3: "var(--color-accent-gold)",
};

const BUCKET_LABEL: Record<Bucket, string> = {
  0: "rest",
  1: "light",
  2: "steady",
  3: "heavy",
};

function formatDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  return d.toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

interface HoverState {
  day: HeatmapDay;
  x: number;
  y: number;
}

export function WorkoutHeatmap() {
  const { data, isLoading } = useWorkoutHeatmap(12);
  const weeks = useMemo(() => data?.weeks ?? [], [data]);
  const [hover, setHover] = useState<HoverState | null>(null);

  const totals = useMemo(() => {
    let activeDays = 0;
    let totalMin = 0;
    for (const w of weeks) {
      for (const d of w.days) {
        if (d.duration_minutes > 0) {
          activeDays += 1;
          totalMin += d.duration_minutes;
        }
      }
    }
    return { activeDays, totalMin };
  }, [weeks]);

  // Month labels: emit one label at the first week-column whose Monday's month
  // differs from the previous week's Monday's month. Skip the very first week
  // column to avoid label collision with the second month.
  const monthLabels = useMemo(() => {
    const labels: { x: number; text: string }[] = [];
    let lastMonth = -1;
    weeks.forEach((week, wi) => {
      const monday = week.days[0]?.date;
      if (!monday) return;
      const m = new Date(`${monday}T00:00:00`).getMonth();
      if (m !== lastMonth) {
        if (wi > 0) {
          labels.push({
            x: LEFT_PAD + wi * (CELL + GAP),
            text: MONTH_NAMES[m],
          });
        }
        lastMonth = m;
      }
    });
    return labels;
  }, [weeks]);

  if (isLoading) {
    return (
      <section className="mb-6">
        <h2 className="text-xs uppercase tracking-wide text-text-dim mb-2">
          Movement
        </h2>
        <div
          className="w-full max-w-md h-[140px] rounded-md bg-bg-chip/50 animate-pulse"
          aria-hidden
        />
      </section>
    );
  }

  if (weeks.length === 0) {
    return (
      <section className="mb-6">
        <h2 className="text-xs uppercase tracking-wide text-text-dim mb-2">
          Movement
        </h2>
        <p className="italic text-sm text-text-dim py-6">
          Movement shows up here.
        </p>
      </section>
    );
  }

  const numWeeks = weeks.length;
  const innerW = numWeeks * (CELL + GAP) - GAP;
  const innerH = 7 * (CELL + GAP) - GAP;
  const w = LEFT_PAD + innerW;
  const h = TOP_PAD + innerH;

  // Day-of-week labels — show only Mon, Wed, Fri to avoid crowding (rows 0,2,4).
  const dayLabels: { y: number; text: string }[] = [
    { y: TOP_PAD + 0 * (CELL + GAP) + CELL - 2, text: "Mon" },
    { y: TOP_PAD + 2 * (CELL + GAP) + CELL - 2, text: "Wed" },
    { y: TOP_PAD + 4 * (CELL + GAP) + CELL - 2, text: "Fri" },
  ];

  const allEmpty = totals.activeDays === 0;

  return (
    <section className="mb-6 relative">
      <div className="flex items-baseline justify-between mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          Movement
        </h2>
        <span className="text-xs text-text-dim font-mono">
          {allEmpty
            ? `last ${numWeeks} weeks`
            : `${totals.activeDays} active days · ${Math.round(
                totals.totalMin / 60,
              )}h total`}
        </span>
      </div>

      <div className="relative">
        <svg
          data-testid="heatmap"
          viewBox={`0 0 ${w} ${h}`}
          width="100%"
          className="block max-w-md"
          role="img"
          aria-label={`Workout heatmap, last ${numWeeks} weeks`}
          onMouseLeave={() => setHover(null)}
        >
          {/* Month labels */}
          {monthLabels.map((lbl) => (
            <text
              key={`m-${lbl.x}-${lbl.text}`}
              x={lbl.x}
              y={TOP_PAD - 5}
              fontSize={9}
              fill="var(--color-text-dim)"
              fontFamily="var(--font-family-sans)"
            >
              {lbl.text}
            </text>
          ))}

          {/* Day-of-week labels */}
          {dayLabels.map((lbl) => (
            <text
              key={`d-${lbl.text}`}
              x={0}
              y={lbl.y}
              fontSize={9}
              fill="var(--color-text-dim)"
              fontFamily="var(--font-family-sans)"
            >
              {lbl.text}
            </text>
          ))}

          {/* Cells */}
          {weeks.map((week, wi) =>
            week.days.map((day, di) => {
              const b = bucketFor(day.duration_minutes);
              const cx = LEFT_PAD + wi * (CELL + GAP);
              const cy = TOP_PAD + di * (CELL + GAP);
              const isHovered =
                hover?.day.date === day.date && day.date.length > 0;
              return (
                <rect
                  key={`${wi}-${di}`}
                  x={cx}
                  y={cy}
                  width={CELL}
                  height={CELL}
                  rx={2}
                  fill={BUCKET_FILL[b]}
                  stroke={
                    isHovered
                      ? "var(--color-text-primary)"
                      : "var(--color-border-subtle)"
                  }
                  strokeWidth={isHovered ? 1.2 : 0.5}
                  onMouseEnter={() =>
                    setHover({ day, x: cx + CELL / 2, y: cy })
                  }
                  onFocus={() =>
                    setHover({ day, x: cx + CELL / 2, y: cy })
                  }
                  onBlur={() => setHover(null)}
                  tabIndex={0}
                  style={{ cursor: "pointer", outline: "none" }}
                  aria-label={`${formatDate(day.date)}: ${
                    day.duration_minutes
                  } minutes${
                    day.exercise_names.length
                      ? ", " + day.exercise_names.join(", ")
                      : ""
                  }`}
                >
                  <title>{`${formatDate(day.date)} — ${
                    day.duration_minutes > 0
                      ? `${day.duration_minutes} min${
                          day.exercise_names.length
                            ? " · " + day.exercise_names.join(", ")
                            : ""
                        }`
                      : "rest"
                  }`}</title>
                </rect>
              );
            }),
          )}
        </svg>

        {/* Custom tooltip — positioned absolutely over the SVG */}
        {hover && (
          <div
            role="tooltip"
            className="pointer-events-none absolute z-10 rounded-md bg-bg-button-primary text-text-oncard-dark px-2 py-1.5 text-xs shadow-floating"
            style={{
              left: `calc(${(hover.x / w) * 100}% )`,
              top: `calc(${(hover.y / h) * 100}% - 8px)`,
              transform: "translate(-50%, -100%)",
              whiteSpace: "nowrap",
            }}
          >
            <div className="font-medium">{formatDate(hover.day.date)}</div>
            <div className="font-mono opacity-80">
              {hover.day.duration_minutes > 0
                ? `${hover.day.duration_minutes} min · ${
                    BUCKET_LABEL[bucketFor(hover.day.duration_minutes)]
                  }`
                : "rest day"}
            </div>
            {hover.day.exercise_names.length > 0 && (
              <div className="opacity-70 mt-0.5 max-w-[180px] truncate">
                {hover.day.exercise_names.join(", ")}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Legend */}
      <div className="mt-2 flex items-center gap-1.5 text-[10px] text-text-dim">
        <span className="mr-1">Less</span>
        {([0, 1, 2, 3] as Bucket[]).map((b) => (
          <span
            key={b}
            aria-label={BUCKET_LABEL[b]}
            title={BUCKET_LABEL[b]}
            className="inline-block rounded-[2px] border border-border-subtle"
            style={{
              width: 10,
              height: 10,
              background: BUCKET_FILL[b],
            }}
          />
        ))}
        <span className="ml-1">More</span>
        {allEmpty && (
          <span className="ml-auto italic">
            Log a workout to light up the grid.
          </span>
        )}
      </div>
    </section>
  );
}
