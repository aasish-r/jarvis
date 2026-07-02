import { useEffect, useMemo, useState } from "react";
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

function isActiveParentGoal(goal: Goal, allGoals: Goal[]) {
  return (
    !goal.parent_goal_id &&
    goal.status === "active" &&
    allGoals.some((child) => child.parent_goal_id === goal.id && child.status === "active")
  );
}

export function Progress() {
  const goalsQ = useQuery({
    queryKey: ["goals"],
    queryFn: listGoals,
    staleTime: 60_000,
  });
  const goals = goalsQ.data ?? [];
  const parentGoals = useMemo(
    () => goals.filter((goal) => isActiveParentGoal(goal, goals)),
    [goals],
  );
  const [selectedGoalId, setSelectedGoalId] = useState<string | null>(null);
  const [visibleMonth, setVisibleMonth] = useState(currentMonthIso());

  useEffect(() => {
    if (!parentGoals.length) {
      setSelectedGoalId(null);
      return;
    }
    if (selectedGoalId) return;
    const first = parentGoals[0];
    setSelectedGoalId(first.id);
    setVisibleMonth(first.created_at.slice(0, 7));
  }, [parentGoals, selectedGoalId]);

  const calendarQ = useQuery({
    queryKey: ["progress", "transformation-calendar", selectedGoalId, visibleMonth],
    queryFn: () => {
      const { start, end } = monthWindow(visibleMonth);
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

  if (parentGoals.length === 0) {
    return (
      <div className="max-w-[760px] mx-auto">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-6">
          Progress
        </h1>
        <p className="text-sm text-text-dim italic">
          Create one parent goal to start a transformation calendar.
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
              setSelectedGoalId(nextId);
              const nextGoal = parentGoals.find((goal) => goal.id === nextId);
              if (nextGoal) {
                setVisibleMonth(nextGoal.created_at.slice(0, 7));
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
      </div>

      <ProgressTransformationCalendar
        response={response}
        monthIso={visibleMonth}
        onMonthChange={(nextMonth) => setVisibleMonth(nextMonth)}
      />
    </div>
  );
}

