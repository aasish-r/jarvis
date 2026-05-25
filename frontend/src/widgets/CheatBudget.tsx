import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { todayLocalIso } from "../lib/dates";

function todayIso() {
  return todayLocalIso();
}

function Dots({ used, limit }: { used: number; limit: number }) {
  return (
    <span className="inline-flex gap-1">
      {Array.from({ length: limit }).map((_, i) => (
        <span
          key={i}
          data-testid="cheat-dot"
          className={`w-2 h-2 rounded-full ${i < used ? "bg-accent-gold" : "bg-bg-chip border border-border-subtle"}`}
        />
      ))}
    </span>
  );
}

export function CheatBudget() {
  const { data } = useFitnessDashboard(todayIso());
  if (!data) return <p className="italic text-xs text-text-dim">…</p>;
  const b = data.cheat_budget;
  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="text-text-muted">Cheat meals</span>
        <span className="flex items-center gap-2 text-text-secondary">
          <Dots used={b.meals_used} limit={b.meals_limit} />
          {b.meals_used} of {b.meals_limit}
        </span>
      </div>
      <div className="flex items-center justify-between">
        <span className="text-text-muted">Skipped workouts</span>
        <span className="flex items-center gap-2 text-text-secondary">
          <Dots
            used={b.workouts_skipped_used}
            limit={b.workouts_skipped_limit}
          />
          {b.workouts_skipped_used} of {b.workouts_skipped_limit}
        </span>
      </div>
    </div>
  );
}
