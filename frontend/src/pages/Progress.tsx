import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";
import { getTransformationCalendar } from "../api/progress";
import { ProgressTransformationCalendar } from "../components/ProgressTransformationCalendar";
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
  const [userGoalId, setUserGoalId] = useState<string | null>(null);
  const [visibleMonth, setVisibleMonth] = useState<string | null>(null);

  // Derive effective goal: prefer user selection, auto-pick first active goal.
  const selectedGoalId = useMemo(() => {
    if (userGoalId != null) return userGoalId;
    if (activeGoals.length > 0) return activeGoals[0].id;
    return null;
  }, [userGoalId, activeGoals]);

  // Derive the month to display: prefer user's navigated month,
  // then the first active goal's creation month, then current month.
  const effectiveMonth = useMemo(() => {
    if (visibleMonth != null) return visibleMonth;
    if (activeGoals.length > 0) return activeGoals[0].created_at.slice(0, 7);
    return currentMonthIso();
  }, [visibleMonth, activeGoals]);

  const calendarQ = useQuery({
    queryKey: ["progress", "transformation-calendar", selectedGoalId, effectiveMonth],
    queryFn: () => {
      const { start, end } = monthWindow(effectiveMonth);
      return getTransformationCalendar({
        goalId: selectedGoalId,
        start,
        end,
      });
    },
    enabled: selectedGoalId !== null,
    staleTime: 30_000,
  });

  if (goalsQ.isLoading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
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
      </div>
    );
  }

  if (activeGoals.length === 0) {
    return (
      <div className="max-w-[760px] mx-auto">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm text-text-dim italic">
          Create a goal to start tracking your progress.
        </p>
      </div>
    );
  }

  if (calendarQ.isLoading || !calendarQ.data) {
    return (
      <div className="max-w-[760px] mx-auto">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading calendar…</p>
      </div>
    );
  }

  const response = calendarQ.data as TransformationCalendarResponse;

  return (
    <div className="max-w-[760px] mx-auto">
      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Progress
        </h1>
        <label className="flex items-center gap-2 text-[10px] uppercase tracking-[0.12em] text-text-dim">
          Goal
          <select
            value={selectedGoalId ?? ""}
            onChange={(event) => {
              const nextId = event.target.value || null;
              setUserGoalId(nextId);
              setVisibleMonth(null);
              const nextGoal = activeGoals.find((goal) => goal.id === nextId);
              if (nextGoal) {
                setVisibleMonth(nextGoal.created_at.slice(0, 7));
              }
            }}
            className="rounded-full border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary"
          >
            {activeGoals.map((goal) => (
              <option key={goal.id} value={goal.id}>
                {goal.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <ProgressTransformationCalendar
        response={response}
        monthIso={effectiveMonth}
        onMonthChange={(nextMonth) => setVisibleMonth(nextMonth)}
      />
    </div>
  );
}
