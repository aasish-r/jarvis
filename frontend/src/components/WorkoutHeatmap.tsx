import { useWorkoutHeatmap } from "../hooks/useWorkoutHeatmap";

const CELL = 14;
const GAP = 2;

export function WorkoutHeatmap() {
  const { data, isLoading } = useWorkoutHeatmap(12);
  const weeks = data?.weeks ?? [];
  if (!isLoading && weeks.length === 0) {
    return <p className="italic text-sm text-text-dim py-6">Movement shows up here.</p>;
  }
  if (weeks.length === 0) {
    return null;
  }

  const w = 12 * (CELL + GAP);
  const h = 7 * (CELL + GAP);

  function intensity(min: number): string {
    if (min === 0) return "fill-bg-chip";
    if (min < 20) return "fill-accent-gold/30";
    if (min < 45) return "fill-accent-gold/60";
    return "fill-accent-gold";
  }

  return (
    <section className="mb-6">
      <h2 className="text-xs uppercase tracking-wide text-text-dim mb-2">Movement</h2>
      <svg data-testid="heatmap" viewBox={`0 0 ${w} ${h}`} className="w-full max-w-md">
        {weeks.map((week, wi) =>
          week.days.map((day, di) => (
            <rect
              key={`${wi}-${di}`}
              x={wi * (CELL + GAP)}
              y={di * (CELL + GAP)}
              width={CELL}
              height={CELL}
              rx={2}
              className={intensity(day.duration_minutes)}
            >
              <title>{`${day.date}: ${day.duration_minutes} min`}</title>
            </rect>
          )),
        )}
      </svg>
    </section>
  );
}
