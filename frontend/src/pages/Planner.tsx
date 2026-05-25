import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useState } from "react";
import { PlannerHeader } from "../components/PlannerHeader";
import { ReasoningRail } from "../components/ReasoningRail";
import { TaskRail } from "../components/TaskRail";
import { TimeGrid } from "../components/TimeGrid";
import { useDayPlan } from "../hooks/useDayPlan";
import { plannerPageStore } from "../stores/plannerPageStore";

export function Planner() {
  const [selectedDate, setSelectedDate] = useState(
    () => new Date().toISOString().slice(0, 10),
  );

  const { dayPlan, loading, error, refetch } = useDayPlan(selectedDate);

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
      <div className="flex-1 min-w-0 bg-bg-page flex flex-col">
        <PlannerHeader
          selectedDate={selectedDate}
          onSelectDate={setSelectedDate}
        />

        {/* Loading state */}
        {loading && (
          <div className="flex-1 flex items-center justify-center">
            <p className="text-[11px] text-text-muted">Loading...</p>
          </div>
        )}

        {/* Error state */}
        {!loading && error && (
          <div className="flex-1 flex items-center justify-center px-6">
            <div className="bg-bg-card border border-border-default rounded-md p-4 max-w-sm">
              <h2 className="text-accent-red font-medium text-sm">
                Couldn&apos;t load your plan
              </h2>
              <p className="text-sm text-text-muted mt-1">
                Check your connection and try again.
              </p>
              <button
                type="button"
                onClick={() => refetch()}
                className="text-xs text-accent-gold hover:underline mt-2"
              >
                Retry
              </button>
            </div>
          </div>
        )}

        {/* Time grid with data */}
        {!loading && !error && (
          <TimeGrid
            scheduledBlocks={dayPlan?.scheduled_blocks ?? []}
            gcalEvents={dayPlan?.gcal_events ?? []}
            selectedDate={selectedDate}
          />
        )}
      </div>

      {/* Right: Reasoning Rail */}
      <ReasoningRail guidelines={dayPlan.guidelines} />
    </div>
  );
}
