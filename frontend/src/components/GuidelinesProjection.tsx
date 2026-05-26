import type { GuidelineProgress, ProposedBlock } from "../types/api";
import { GuidelinesProgress } from "./GuidelinesProgress";

interface Props {
  guidelines: GuidelineProgress[];
  proposedBlocks: ProposedBlock[];
}

export function GuidelinesProjection({ guidelines, proposedBlocks }: Props) {
  const activeTimeBudgets = guidelines.filter(
    (g) => g.dow_applies_today && g.kind === "time_budget" && g.time_budget,
  );

  // If no time budgets, fall back to standard rendering
  if (activeTimeBudgets.length === 0) {
    return <GuidelinesProgress guidelines={guidelines} />;
  }

  // Calculate projected additional minutes per effort_category from proposed blocks
  const projectedMinutesByCategory: Record<string, number> = {};
  for (const block of proposedBlocks) {
    if (!block.effort_category) continue;
    const startMinutes = timeToMinutes(block.starts_at);
    const endMinutes = timeToMinutes(block.ends_at);
    if (startMinutes === null || endMinutes === null) continue;
    const duration = endMinutes - startMinutes;
    if (duration <= 0) continue;
    projectedMinutesByCategory[block.effort_category] =
      (projectedMinutesByCategory[block.effort_category] ?? 0) + duration;
  }

  return (
    <div className="space-y-2">
      <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
        Guidelines (if accepted)
      </div>
      {activeTimeBudgets.map((g) => {
        const tb = g.time_budget!;
        const projected = projectedMinutesByCategory[tb.category] ?? 0;
        const totalMinutes = tb.current_minutes + projected;
        const totalHours = (totalMinutes / 60).toFixed(1);
        const targetHours = (tb.target_minutes / 60).toFixed(1);
        const percent =
          tb.target_minutes > 0
            ? Math.min(100, (totalMinutes / tb.target_minutes) * 100)
            : 0;
        const isOver = totalMinutes > tb.target_minutes;

        return (
          <div key={g.guideline_id} className="px-3 py-1">
            <div className="text-[11px] text-text-primary mb-1">
              {tb.category}: {totalHours}h / {targetHours}h
              {projected > 0 && (
                <span className="text-accent-gold ml-1">
                  (+{Math.round(projected)}m)
                </span>
              )}
            </div>
            <div className="h-1 rounded-full bg-border-default overflow-hidden">
              <div
                className={`h-full rounded-full transition-all ${isOver ? "bg-accent-red" : "bg-accent-gold"}`}
                style={{ width: `${percent}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function timeToMinutes(time: string): number | null {
  const parts = time.split(":");
  if (parts.length < 2) return null;
  const h = parseInt(parts[0], 10);
  const m = parseInt(parts[1], 10);
  if (isNaN(h) || isNaN(m)) return null;
  return h * 60 + m;
}
