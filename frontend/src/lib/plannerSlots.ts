import { addDays } from "./dates";
import type { TaskSummaryOut, TimeBlockOut } from "../types/planner";

export function timeToMinutes(time: string): number {
  const [hours, minutes] = time.slice(0, 5).split(":").map(Number);
  return hours * 60 + minutes;
}

export function minutesToTime(totalMinutes: number): string {
  const minutesInDay = 24 * 60;
  const normalized =
    ((totalMinutes % minutesInDay) + minutesInDay) % minutesInDay;
  const hours = Math.floor(normalized / 60);
  const minutes = normalized % 60;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
}

export function addMinutesToTime(time: string, minutes: number): string {
  return minutesToTime(timeToMinutes(time) + minutes);
}

/**
 * Add minutes to an offset-free local wall clock, rolling over the day. The
 * server reads an offset-free value as local time, so no timezone math happens
 * here. `start` is a `YYYY-MM-DDTHH:MM` local datetime.
 */
export function addMinutesToWallClock(start: string, minutes: number): string {
  const [datePart, time = "00:00:00"] = start.split("T");
  const total = timeToMinutes(time) + minutes;
  const dayShift = Math.floor(total / (24 * 60));
  return `${addDays(datePart, dayShift)}T${minutesToTime(total)}:00`;
}

/** The `HH:MM` portion of either an ISO datetime or a bare time string. */
export function timePart(value: string): string {
  return value.includes("T") ? value.slice(11, 16) : value.slice(0, 5);
}

/** The local `YYYY-MM-DD` a local ISO wall clock sits on. */
export function localDate(iso?: string | null): string | null {
  return iso && iso.length >= 10 ? iso.slice(0, 10) : null;
}

/** The `HH:MM` of a local ISO wall clock, or null when it is not a datetime. */
export function localTime(iso?: string | null): string | null {
  if (!iso || !iso.includes("T")) return null;
  const time = iso.slice(11, 16);
  return time.length === 5 ? time : null;
}

export function buildDateTime(date: string, time: string): string {
  return `${date}T${time.slice(0, 5)}:00`;
}

/** The end of a slot as an ISO datetime, from its date, start time, and duration. */
export function slotEnd(
  date: string,
  startTime: string,
  durationMins: number,
): string {
  return buildDateTime(date, addMinutesToTime(startTime, durationMins));
}

export function compareTimes(left: string, right: string): number {
  return timeToMinutes(left) - timeToMinutes(right);
}

export function durationMinutes(startTime: string, endTime: string): number {
  return compareTimes(endTime, startTime);
}

/** Readable text for a snake_case token, for example `in_progress` → `in progress`. */
export function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

/**
 * A `HH:MM – HH:MM` range from either ISO datetimes or bare times. When no end
 * is present, returns the start time alone.
 */
export function formatTimeRange(
  startsAt: string,
  endsAt?: string | null,
): string {
  const start = timePart(startsAt);
  return endsAt ? `${start} – ${timePart(endsAt)}` : start;
}

/** A `HH:MM – HH:MM` range read straight from a block, or its start alone. */
export function timeRangeOf(
  block: Pick<TimeBlockOut, "starts_at" | "ends_at">,
): string {
  return formatTimeRange(block.starts_at, block.ends_at);
}

/** `MM:SS` elapsed since `startsAt`, never negative. */
export function formatElapsed(startsAt: string, now: Date): string {
  const seconds = Math.max(
    0,
    Math.floor((now.getTime() - new Date(startsAt).getTime()) / 1000),
  );
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

export function normalizeSlotTitle(title: string): string | null {
  const trimmed = title.trim();
  return trimmed.length > 0 ? trimmed : null;
}

export function formatEffortCategory(category: string): string {
  return category
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function deriveTaskSlotTitle(task: TaskSummaryOut): string {
  if (task.effort_category) {
    return `${formatEffortCategory(task.effort_category)} Block`;
  }
  return task.title.trim() || "Task Block";
}
