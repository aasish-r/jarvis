import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";
import { getTransformationCalendar } from "../api/progress";
import { ProgressCalendar } from "../components/ProgressCalendar";
import { monthWindow } from "../lib/progressCalendar";
import { queryKeys } from "../lib/queryKeys";
import type { GoalResponse } from "../types/goals";
import type { TransformationCalendarResponse } from "../types/progress";

function currentMonthIso() {
  const now = new Date();
  return `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
}

function isActiveGoal(goal: GoalResponse) {
  return goal.status === "active";
}

export function Progress() {
  const goalsQ = useQuery({
    queryKey: queryKeys.goals(),
    queryFn: listGoals,
    staleTime: 60_000,
  });
  const goals = useMemo(() => goalsQ.data ?? [], [goalsQ.data]);
  const activeGoals = useMemo(
    () => goals.filter((goal) => isActiveGoal(goal)),
    [goals],
  );
  const [selectedParentId, setSelectedParentId] = useState<string | null>(null);
  const [selectedChildId, setSelectedChildId] = useState<string | null>(null);
  const [visibleMonth, setVisibleMonth] = useState<string | null>(null);

  const parentGoals = useMemo(() => {
    return activeGoals.filter((g) => !g.parent_goal_id);
  }, [activeGoals]);

  const effectiveParentId = useMemo(() => {
    if (selectedParentId !== null) return selectedParentId;
    const parentWithChildren = parentGoals.find((parent) =>
      activeGoals.some((child) => child.parent_goal_id === parent.id),
    );
    if (parentWithChildren) return parentWithChildren.id;
    if (parentGoals.length > 0) return parentGoals[0].id;
    return null;
  }, [selectedParentId, parentGoals, activeGoals]);

  const currentChildren = useMemo(() => {
    if (!effectiveParentId) return [];
    return activeGoals.filter((g) => g.parent_goal_id === effectiveParentId);
  }, [activeGoals, effectiveParentId]);

  const effectiveGoalId = useMemo(() => {
    if (selectedChildId && selectedChildId !== "all") {
      return selectedChildId;
    }
    return effectiveParentId;
  }, [effectiveParentId, selectedChildId]);

  // Prefer the user's navigated month; otherwise start at the current month.
  const effectiveMonth = useMemo(() => {
    if (visibleMonth != null) return visibleMonth;
    return currentMonthIso();
  }, [visibleMonth]);

  const calendarQ = useQuery({
    queryKey: queryKeys.progress.transformationCalendar(
      effectiveGoalId,
      effectiveMonth,
    ),
    queryFn: () => {
      const { start, end } = monthWindow(effectiveMonth);
      return getTransformationCalendar({
        goalId: effectiveGoalId,
        start,
        end,
      });
    },
    enabled: effectiveGoalId !== null,
    staleTime: 30_000,
  });

  const response = calendarQ.data as TransformationCalendarResponse | undefined;
  const loading = goalsQ.isLoading || calendarQ.isLoading;

  const handleParentChange = (id: string) => {
    setSelectedParentId(id);
    setSelectedChildId("all");
    const goal = activeGoals.find((g) => g.id === id);
    if (goal) setVisibleMonth(goal.created_at.slice(0, 7));
  };

  const handleChildChange = (id: string) => {
    setSelectedChildId(id);
    const goal = activeGoals.find((g) => g.id === id);
    if (goal) setVisibleMonth(goal.created_at.slice(0, 7));
  };

  return (
    <ProgressCalendar
      goals={activeGoals}
      parentGoals={parentGoals}
      currentChildren={currentChildren}
      effectiveParentId={effectiveParentId}
      response={response}
      loading={loading}
      effectiveMonth={effectiveMonth}
      onParentChange={handleParentChange}
      onChildChange={handleChildChange}
      onMonthChange={setVisibleMonth}
    />
  );
}
