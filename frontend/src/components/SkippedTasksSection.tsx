import type { PlannerTaskSummary, SkippedTask } from "../types/api";

interface Props {
  skippedTasks: SkippedTask[];
  allTasks: PlannerTaskSummary[];
}

export function SkippedTasksSection({ skippedTasks, allTasks }: Props) {
  if (skippedTasks.length === 0) return null;

  return (
    <div className="border-t border-dashed border-border-subtle pt-3 mt-3">
      <div className="text-[11px] uppercase tracking-wider text-text-dim font-medium mb-2">
        Not scheduled
      </div>
      <div className="space-y-2">
        {skippedTasks.map((skipped) => {
          const task = allTasks.find((t) => t.id === skipped.task_id);
          const title = task?.title ?? "Unknown task";
          return (
            <div key={skipped.task_id}>
              <div className="text-[11px] font-normal text-text-muted">
                {title}
              </div>
              <div className="text-[11px] text-text-dim italic">
                {skipped.reasoning}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
