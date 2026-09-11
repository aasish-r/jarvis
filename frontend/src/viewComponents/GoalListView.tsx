import type { ViewComponentProps } from "./registry";

export interface GoalListViewItem {
  id: string;
  name: string;
  description?: string;
  why?: string;
  category?: string;
  life_area?: string;
  parent_goal_id?: string | null;
  status?: string;
  current_value?: number;
  target_value?: number | null;
  target_unit?: string | null;
  deadline?: string | null;
}

export interface GoalListViewPayload extends Record<string, unknown> {
  goals: GoalListViewItem[];
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function progressLabel(goal: GoalListViewItem): string | null {
  const { current_value, target_value, target_unit } = goal;
  if (typeof target_value !== "number") return null;
  const unit = target_unit ? ` ${target_unit}` : "";
  return `${current_value ?? 0} / ${target_value}${unit}`;
}

export function GoalListView({ payload }: ViewComponentProps<GoalListViewPayload>) {
  const goals = payload.goals ?? [];
  if (goals.length === 0) {
    return <p className="text-sm italic text-text-dim">No goals to show.</p>;
  }
  return (
    <ul className="space-y-2" data-testid="goals-list-view">
      {goals.map((goal) => {
        const progress = progressLabel(goal);
        return (
          <li
            key={goal.id}
            className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
          >
            <p className="text-sm text-text-primary">{goal.name}</p>
            {goal.why && (
              <p className="mt-0.5 text-xs italic text-text-muted">— {goal.why}</p>
            )}
            <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-text-dim">
              {goal.status && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {goal.status.replace(/_/g, " ")}
                </span>
              )}
              {goal.life_area && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {goal.life_area}
                </span>
              )}
              {progress && <span>{progress}</span>}
              {goal.deadline && <span>Target {formatDate(goal.deadline)}</span>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
