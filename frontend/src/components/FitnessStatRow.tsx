import type { FitnessDashboard } from "../types/fitness";

interface Props {
  dashboard: FitnessDashboard;
}

function dash<T>(v: T | null | undefined, render: (val: T) => string): string {
  return v === null || v === undefined ? "—" : render(v);
}

export function FitnessStatRow({ dashboard }: Props) {
  const { weight, kcal, workout } = dashboard;
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
      <Card label="Weight">
        <span className="text-lg text-text-primary">
          {dash(weight, (w) => `${w.weight_kg} kg`)}
        </span>
        {weight?.change_7d !== null && weight?.change_7d !== undefined && (
          <span className="text-xs text-text-muted">
            {weight.change_7d >= 0 ? "+" : ""}
            {weight.change_7d.toFixed(1)} kg / 7d
          </span>
        )}
      </Card>
      <Card label="Calories">
        <span className="text-lg text-text-primary">
          {kcal.consumed} / {dash(kcal.target, (t) => String(t))}
        </span>
        <span className="text-xs text-text-muted">
          {dash(kcal.deficit_today, (d) =>
            d >= 0 ? `${d} under (net)` : `${-d} over (net)`,
          )}
        </span>
      </Card>
      <Card label="Macros">
        <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm text-text-primary">
          <span>Protein {kcal.protein_g}g</span>
          <span>Carbs {kcal.carbs_g}g</span>
          <span>Fat {kcal.fat_g}g</span>
          <span>Fiber {kcal.fiber_g}g</span>
        </div>
      </Card>
      <Card label="Activity burn">
        <span className="text-lg text-text-primary">
          {dash(
            dashboard.activity_burn ?? workout?.calories_burned,
            (burn) => `${burn} kcal`,
          )}
        </span>
        {workout && workout.minutes_today > 0 && (
          <span className="text-xs text-text-muted">
            {workout.minutes_today} min
            {workout.exercise_names.length > 0 &&
              ` · ${workout.exercise_names.slice(0, 2).join(", ")}`}
          </span>
        )}
      </Card>
    </div>
  );
}

function Card({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="border border-border-subtle rounded-md p-3 bg-bg-card flex flex-col gap-1">
      <span className="text-tiny uppercase tracking-wide text-text-dim">
        {label}
      </span>
      {children}
    </div>
  );
}
