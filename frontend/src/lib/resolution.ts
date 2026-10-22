import { todayLocalIso } from "./dates";
import { localDate, localTime } from "./plannerSlots";
import type { TaskResponse } from "../types/tasks";
import type { TimeBlockOut } from "../types/planner";

// The wall clock lives in `plannerSlots`; re-exported so the resolution
// derivations keep one import seam for their callers.
export { addMinutesToWallClock, localDate, localTime } from "./plannerSlots";

/**
 * One item a resolution can be written against (#208).
 *
 * It is deliberately a read of the day plan (or of a scheduled task), not a new
 * API shape: a block carries its own start/end, a task its scheduled slot. Every
 * derived value here is a pure function of that read, so the sheet and the pages
 * that open it agree without either owning arithmetic.
 */
export interface ResolutionTarget {
  refType: "time_block" | "task";
  refId: string;
  title: string;
  /** planned | missed | in_progress | done | confirmed | … */
  status: string;
  minutes?: number | null;
  /** API local ISO with offset for blocks. */
  startsAt?: string | null;
  endsAt?: string | null;
  /** `block.series_id != null`: a move asks which slots it applies to. */
  recurring?: boolean;
  /** task YYYY-MM-DD */
  scheduledDate?: string | null;
  /** task HH:MM */
  scheduledTime?: string | null;
  focusBlock?: boolean;
  /** The local day the outcome belongs to; defaults to the item's own day. */
  day?: string | null;
}

/** The item's own length: its block span, its estimate, or half an hour. */
export function resolutionMinutes(target: ResolutionTarget): number {
  if (target.minutes && target.minutes > 0) return target.minutes;
  if (target.startsAt && target.endsAt) {
    const span =
      new Date(target.endsAt).getTime() - new Date(target.startsAt).getTime();
    if (span > 0) return Math.round(span / 60_000);
  }
  return 30;
}

/** What the item is, in the sheet's own words. */
export function resolutionKind(target: ResolutionTarget): string {
  if (target.focusBlock) return "focus block";
  return target.refType === "task" ? "task" : "task block";
}

/** `10:00 – 11:00`, or the scheduled slot for a task. */
export function resolutionTimeRange(target: ResolutionTarget): string | null {
  const start = localTime(target.startsAt);
  if (start) {
    const end = localTime(target.endsAt);
    return end ? `${start} – ${end}` : start;
  }
  if (target.scheduledDate) {
    return target.scheduledTime
      ? `${target.scheduledDate} · ${target.scheduledTime}`
      : target.scheduledDate;
  }
  return null;
}

/** The local day the item belongs to; a disposition is scoped to it. */
export function targetDay(target: ResolutionTarget): string {
  return (
    target.day ??
    (target.refType === "time_block"
      ? localDate(target.startsAt)
      : target.scheduledDate) ??
    todayLocalIso()
  );
}

/** A planner block read from the day plan, ready for the sheet. */
export function targetFromBlock(block: TimeBlockOut): ResolutionTarget {
  return {
    refType: "time_block",
    refId: block.id,
    title: block.title,
    status: block.status,
    startsAt: block.starts_at,
    endsAt: block.ends_at,
    recurring: Boolean(block.series_id),
    focusBlock: block.block_type === "focus",
    day: localDate(block.starts_at),
  };
}

/** A scheduled task read from the tasks surfaces, ready for the sheet. */
export function targetFromTask(task: TaskResponse): ResolutionTarget {
  return {
    refType: "task",
    refId: task.id,
    title: task.title,
    status: task.status,
    minutes: task.estimated_minutes,
    scheduledDate: task.scheduled_date,
    scheduledTime: task.scheduled_time,
    day: task.scheduled_date,
  };
}
