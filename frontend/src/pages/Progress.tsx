import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";
import { getTransformationCalendar } from "../api/progress";
import { ProgressTransformationCalendar } from "../components/ProgressTransformationCalendar";
import { WeeklyReflectionArchive } from "../components/WeeklyReflectionArchive";
import { monthWindow } from "../lib/progressCalendar";
import type { Goal, TransformationCalendarResponse } from "../types/api";

function currentMonthIso() {
  const now = new Date();
  return `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
}

function isActiveGoal(goal: Goal) {
  return goal.status === "active";
}

export function Progress() {
  const goalsQ = useQuery({
    queryKey: ["goals"],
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

  // Derive the month to display: prefer user's navigated month,
  // then the effective goal's creation month, then current month.
  const effectiveMonth = useMemo(() => {
    if (visibleMonth != null) return visibleMonth;
    const targetGoal = activeGoals.find((g) => g.id === effectiveGoalId);
    if (targetGoal) return targetGoal.created_at.slice(0, 7);
    return currentMonthIso();
  }, [visibleMonth, activeGoals, effectiveGoalId]);

  const calendarQ = useQuery({
    queryKey: [
      "progress",
      "transformation-calendar",
      effectiveGoalId,
      effectiveMonth,
    ],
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

  if (goalsQ.isLoading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
        <WeeklyReflectionArchive />
      </div>
    );
  }

  if (goalsQ.isError) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Could not load goals.</p>
        <WeeklyReflectionArchive />
      </div>
    );
  }

  if (activeGoals.length === 0) {
    return (
      <div className="max-w-[1100px] mx-auto">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm text-text-dim italic">
          Create a goal to start tracking your progress.
        </p>
        <WeeklyReflectionArchive />
      </div>
    );
  }

  if (calendarQ.isLoading || !calendarQ.data) {
    return (
      <div className="max-w-[1100px] mx-auto">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading calendar…</p>
        <WeeklyReflectionArchive />
      </div>
    );
  }

  const response = calendarQ.data as TransformationCalendarResponse;

  return (
    <div className="max-w-[1100px] mx-auto">
      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Progress
        </h1>
        <div className="flex items-center gap-4">
          <label className="flex items-center gap-2 text-[10px] uppercase tracking-[0.12em] text-text-dim">
            Goal
            <select
              value={effectiveParentId ?? ""}
              onChange={(event) => {
                const nextParentId = event.target.value || null;
                setSelectedParentId(nextParentId);
                setSelectedChildId("all");
                setVisibleMonth(null);
                const parentGoal = activeGoals.find(
                  (goal) => goal.id === nextParentId,
                );
                if (parentGoal) {
                  setVisibleMonth(parentGoal.created_at.slice(0, 7));
                }
              }}
              className="rounded-full border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary"
            >
              {parentGoals.map((goal) => (
                <option key={goal.id} value={goal.id}>
                  {goal.name}
                </option>
              ))}
            </select>
          </label>

          {currentChildren.length > 0 && (
            <label className="flex items-center gap-2 text-[10px] uppercase tracking-[0.12em] text-text-dim">
              Sub-Goal
              <select
                value={selectedChildId ?? "all"}
                onChange={(event) => {
                  const nextChildId = event.target.value || "all";
                  setSelectedChildId(nextChildId);
                  setVisibleMonth(null);
                  const targetGoalId =
                    nextChildId === "all" ? effectiveParentId : nextChildId;
                  const targetGoal = activeGoals.find(
                    (goal) => goal.id === targetGoalId,
                  );
                  if (targetGoal) {
                    setVisibleMonth(targetGoal.created_at.slice(0, 7));
                  }
                }}
                className="rounded-full border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary"
              >
                <option value="all">All Children</option>
                {currentChildren.map((goal) => (
                  <option key={goal.id} value={goal.id}>
                    {goal.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </div>

      <ProgressTransformationCalendar
        response={response}
        monthIso={effectiveMonth}
        onMonthChange={(nextMonth) => setVisibleMonth(nextMonth)}
      />
      <WeeklyReflectionArchive />
    </div>
  );
}
