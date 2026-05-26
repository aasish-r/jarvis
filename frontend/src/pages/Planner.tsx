import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useState } from "react";
import { PlannerHeader } from "../components/PlannerHeader";
import { PlannerSetupCard } from "../components/PlannerSetupCard";
import { ReasoningRail } from "../components/ReasoningRail";
import { TaskRail } from "../components/TaskRail";
import { TimeGrid } from "../components/TimeGrid";
import { useDayPlan } from "../hooks/useDayPlan";
import { usePlannerSlots } from "../hooks/usePlannerSlots";
import { useSettings } from "../hooks/useSettings";
import { plannerPageStore } from "../stores/plannerPageStore";
import type {
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotCreateRequest,
} from "../types/api";

export function Planner() {
  const [selectedDate, setSelectedDate] = useState(
    () => new Date().toISOString().slice(0, 10),
  );

  const { dayPlan, loading, error, refetch } = useDayPlan(selectedDate);
  const { createSlot, updateSlot, deleteSlot } =
    usePlannerSlots(selectedDate);
  const { settings, update: updateSettings } = useSettings();

  const showSetupCard = settings?.show_planner_setup !== false;

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;

      if (!source || !target) return;

      // CASE 1: Rail-to-grid (create slot)
      if (source.type === "backlog" && target.zone === "grid-slot") {
        const task = source.task as PlannerTaskSummary;
        const startsAt = target.startsAt as string; // e.g. "09:00"
        const starts_at = `${selectedDate}T${startsAt}:00`;
        const durationMin = task.estimated_minutes || 30;
        // Compute ends_at using string math to avoid timezone conversion
        const [startH, startM] = startsAt.split(":").map(Number);
        const totalMin = startH * 60 + startM + durationMin;
        const endH = String(Math.floor(totalMin / 60) % 24).padStart(2, "0");
        const endM = String(totalMin % 60).padStart(2, "0");
        const ends_at = `${selectedDate}T${endH}:${endM}:00`;

        createSlot({
          block_type: "task",
          source: "manual",
          starts_at,
          ends_at,
          task_ids: [task.id],
          effort_category: task.effort_category as SlotCreateRequest["effort_category"],
        });
        return;
      }

      // CASE 2: Grid-to-grid (move block)
      if (
        source.zone === "grid-block" &&
        source.type === "scheduled" &&
        target.zone === "grid-slot"
      ) {
        const block = source.block as PlannerTimeBlock;
        const newStartsAt = target.startsAt as string; // e.g. "11:00"
        const newStartsAtIso = `${selectedDate}T${newStartsAt}:00`;

        // Preserve original duration using string math (avoid UTC conversion)
        const origStartTime = block.starts_at.includes("T")
          ? block.starts_at.split("T")[1].slice(0, 5)
          : block.starts_at.slice(0, 5);
        const origEndTime = block.ends_at.includes("T")
          ? block.ends_at.split("T")[1].slice(0, 5)
          : block.ends_at.slice(0, 5);
        const [osH, osM] = origStartTime.split(":").map(Number);
        const [oeH, oeM] = origEndTime.split(":").map(Number);
        const durationMin = (oeH * 60 + oeM) - (osH * 60 + osM);

        const [nsH, nsM] = newStartsAt.split(":").map(Number);
        const totalMin = nsH * 60 + nsM + durationMin;
        const endH = String(Math.floor(totalMin / 60) % 24).padStart(2, "0");
        const endM = String(totalMin % 60).padStart(2, "0");
        const newEndsAtIso = `${selectedDate}T${endH}:${endM}:00`;

        updateSlot({
          id: block.id,
          data: { starts_at: newStartsAtIso, ends_at: newEndsAtIso },
        });
        return;
      }
    },
    [selectedDate, createSlot, updateSlot],
  );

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

  const handleDismissSetup = () => {
    updateSettings({ show_planner_setup: false });
  };

  return (
    <div className="relative h-[calc(100vh-56px)]">
      {/* Main planner layout */}
      <div
        className={`flex h-full ${showSetupCard ? "opacity-25" : "opacity-100"} transition-opacity duration-300`}
      >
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
              onDeleteBlock={deleteSlot}
              onResizeBlock={(id, newEndsAt) =>
                updateSlot({ id, data: { ends_at: newEndsAt } })
              }
            />
          )}
        </div>

        {/* Right: Reasoning Rail */}
        <ReasoningRail guidelines={dayPlan.guidelines} />
      </div>

      {/* Setup card overlay */}
      {showSetupCard && (
        <div className="absolute inset-0 flex items-center justify-center z-20">
          <PlannerSetupCard
            hasScheduledBlocks={(dayPlan?.scheduled_blocks ?? []).length > 0}
            onDismiss={handleDismissSetup}
          />
        </div>
      )}
    </div>
  );
}
