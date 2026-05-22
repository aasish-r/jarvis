import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";
import { BodyToday } from "../widgets/BodyToday";
import { CheatBudget } from "../widgets/CheatBudget";
import { FitnessMilestones } from "../widgets/FitnessMilestones";
import { JarvisMemory } from "../widgets/JarvisMemory";
import { JarvisNotices } from "../widgets/JarvisNotices";
import { Momentum } from "../widgets/Momentum";
import { OpenGoals } from "../widgets/OpenGoals";
import { OpenLoops } from "../widgets/OpenLoops";
import { Patterns } from "../widgets/Patterns";
import { RelatedEntry } from "../widgets/RelatedEntry";
import { Streak } from "../widgets/Streak";
import { TaskBacklogPeek } from "../widgets/TaskBacklogPeek";
import { TaskPatterns } from "../widgets/TaskPatterns";
import { WeekQuestion } from "../widgets/WeekQuestion";
import { WellbeingToday } from "../widgets/WellbeingToday";
import { Yesterday } from "../widgets/Yesterday";
import { getWidgetDef } from "../widgets/registry";

const WIDGET_COMPONENTS: Record<
  string,
  React.ComponentType<{ data: Record<string, unknown> }>
> = {
  yesterday: Yesterday,
  open_loops: OpenLoops,
  patterns: Patterns,
  body_today: BodyToday,
  open_goals: OpenGoals,
  momentum: Momentum,
  streak: Streak,
  week_question: WeekQuestion,
  related_entry: RelatedEntry,
  jarvis_memory: JarvisMemory,
  task_backlog_peek: TaskBacklogPeek,
  task_patterns: TaskPatterns,
  wellbeing_today: WellbeingToday,
};

// Self-fetching widgets manage their own data via React Query. They don't
// participate in the registry's getWidgetData pipeline.
const SELF_FETCHING_WIDGETS: Record<string, React.ComponentType> = {
  jarvis_notices: JarvisNotices,
  cheat_budget: CheatBudget,
  fitness_milestones: FitnessMilestones,
};

interface Props {
  widgetId: string;
}

export function RailWidget({ widgetId }: Props) {
  const def = getWidgetDef(widgetId);
  const SelfFetching = SELF_FETCHING_WIDGETS[widgetId];
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (SelfFetching) return;
    getWidgetData(widgetId)
      .then((res) => setData(res))
      .catch(() => setError(true));
  }, [widgetId, SelfFetching]);

  if (!def) return null;

  const Component = WIDGET_COMPONENTS[widgetId];

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {def.name}
      </p>
      <div>
        {SelfFetching ? (
          <SelfFetching />
        ) : (
          <>
            {error && <span className="text-text-dim italic text-xs">—</span>}
            {!error && !data && (
              <span className="text-text-dim text-xs">…</span>
            )}
            {!error && data && Component && <Component data={data} />}
          </>
        )}
      </div>
    </div>
  );
}
