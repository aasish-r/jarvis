import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo } from "react";
import { ReasoningRail } from "../components/ReasoningRail";
import { TaskRail } from "../components/TaskRail";
import { useDayPlan } from "../hooks/useDayPlan";
import { formatLocalDate } from "../lib/dates";
import { plannerPageStore } from "../stores/plannerPageStore";

export function Planner() {
  const selectedDate = useMemo(() => formatLocalDate(new Date()), []);
  const { dayPlan, loading } = useDayPlan(selectedDate);

  const handleDragEnd = useCallback((event: DragEndEvent) => {
    // Stub: drag-end handling will be implemented in Plan 10-04
    void event;
  }, []);

  useEffect(() => {
    plannerPageStore.register({ onDragEnd: handleDragEnd });
    return () => plannerPageStore.clear();
  }, [handleDragEnd]);

  if (loading || !dayPlan) {
    return (
      <div className="flex h-[calc(100vh-56px)] items-center justify-center">
        <p className="text-[11px] text-text-muted">Loading planner...</p>
      </div>
    );
  }

  return (
    <div className="flex h-[calc(100vh-56px)]">
      {/* Left: Task Rail */}
      <TaskRail
        unscheduledTasks={dayPlan.unscheduled_tasks}
        guidelines={dayPlan.guidelines}
        selectedDate={selectedDate}
      />

      {/* Center: Time Grid */}
      <div className="flex-1 min-w-0 bg-bg-page">
        <div className="p-4 text-xs text-text-muted">Time Grid</div>
      </div>

      {/* Right: Reasoning Rail */}
      <ReasoningRail guidelines={dayPlan.guidelines} />
    </div>
  );
}
