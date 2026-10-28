import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback } from "react";
import {
  buildDateTime,
  durationMinutes,
  slotEnd,
  timePart,
} from "../lib/plannerSlots";
import { canDrag } from "../lib/slotStatus";
import type {
  SlotCreateRequest,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";

interface UsePlannerDragRescheduleArgs {
  selectedDate: string;
  createSlot: (data: SlotCreateRequest) => void;
  updateSlot: (args: { id: string; data: SlotUpdateRequest }) => void;
}

/**
 * Owns the Workspace drag-and-drop behaviour: a backlog task dropped on a grid
 * slot becomes a new task block, and a scheduled block dropped on another slot
 * moves while preserving its duration. Times go through the wall-clock helpers
 * in `plannerSlots`, so the local date and slot never round-trip through UTC.
 */
export function usePlannerDragReschedule({
  selectedDate,
  createSlot,
  updateSlot,
}: UsePlannerDragRescheduleArgs) {
  return useCallback(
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
        const task = source.task as TaskSummaryOut;
        const startsAt = target.startsAt as string; // e.g. "09:00"
        const durationMin = task.estimated_minutes || 30;

        createSlot({
          block_type: "focus",
          source: "manual",
          starts_at: buildDateTime(selectedDate, startsAt),
          ends_at: slotEnd(selectedDate, startsAt, durationMin),
          life_area: task.life_area,
          task_ids: [task.id],
          effort_category:
            task.effort_category as SlotCreateRequest["effort_category"],
        });
        return;
      }

      // CASE 2: Grid-to-grid (move block)
      if (
        source.zone === "grid-block" &&
        source.type === "scheduled" &&
        target.zone === "grid-slot"
      ) {
        const block = source.block as TimeBlockOut;
        if (!canDrag(block) || !block.ends_at) return;
        const newStartsAt = target.startsAt as string; // e.g. "11:00"
        const durationMin = durationMinutes(
          timePart(block.starts_at),
          timePart(block.ends_at),
        );

        updateSlot({
          id: block.id,
          data: {
            starts_at: buildDateTime(selectedDate, newStartsAt),
            ends_at: slotEnd(selectedDate, newStartsAt, durationMin),
          },
        });
        return;
      }
    },
    [selectedDate, createSlot, updateSlot],
  );
}
