import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";
import { getTransformationCalendar } from "../api/progress";
import { ProgressTransformationCalendar } from "../components/ProgressTransformationCalendar";
import { ShowingUpCard } from "../components/ShowingUpCard";
import { useAuth } from "../hooks/useAuth";
import { monthWindow } from "../lib/progressCalendar";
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
  const { user } = useAuth();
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

  // Prefer the user's navigated month; otherwise start at the current month.
  const effectiveMonth = useMemo(() => {
    if (visibleMonth != null) return visibleMonth;
    return currentMonthIso();
  }, [visibleMonth]);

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
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  if (goalsQ.isError) {
    return (
      <div>
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Could not load goals.</p>
      </div>
    );
  }

  if (activeGoals.length === 0) {
    return (
      <div className="max-w-[1100px] mx-auto">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-6">
          Progress
        </h1>
        <div className="mb-6">
          <ShowingUpCard enabled={Boolean(user)} />
        </div>
        <p className="text-sm text-text-dim italic">
          Create a goal to start tracking your progress.
        </p>
      </div>
    );
  }

  if (calendarQ.isLoading || !calendarQ.data) {
    return (
      <div className="max-w-[1100px] mx-auto">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading calendar…</p>
      </div>
    );
  }

  const response = calendarQ.data as TransformationCalendarResponse;

  return (
    <div className="max-w-[1100px] mx-auto">
      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight">
          Progress
        </h1>
        <div className="flex items-center gap-4">
          <label className="flex items-center gap-2 text-tiny uppercase tracking-label text-text-dim">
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
            <label className="flex items-center gap-2 text-tiny uppercase tracking-label text-text-dim">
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

      <div className="mb-6">
        <ShowingUpCard enabled={Boolean(user)} />
      </div>

      <ProgressTransformationCalendar
        response={response}
        monthIso={effectiveMonth}
        onMonthChange={(nextMonth) => setVisibleMonth(nextMonth)}
      />
    </div>
  );
}
