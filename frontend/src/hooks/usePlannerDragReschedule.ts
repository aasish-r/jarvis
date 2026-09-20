import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback } from "react";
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
 * moves while preserving its duration. Times are built with string math so the
 * local date and wall-clock slot never round-trip through UTC.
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
        if (block.status === "in_progress" || !block.ends_at) return;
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
        const durationMin = oeH * 60 + oeM - (osH * 60 + osM);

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
}
