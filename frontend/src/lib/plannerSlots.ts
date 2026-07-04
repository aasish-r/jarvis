import type { PlannerTaskSummary } from "../types/api";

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

export function buildDateTime(date: string, time: string): string {
  return `${date}T${time.slice(0, 5)}:00`;
}

export function compareTimes(left: string, right: string): number {
  return timeToMinutes(left) - timeToMinutes(right);
}

export function durationMinutes(startTime: string, endTime: string): number {
  return compareTimes(endTime, startTime);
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

export function deriveTaskSlotTitle(task: PlannerTaskSummary): string {
  if (task.effort_category) {
    return `${formatEffortCategory(task.effort_category)} Block`;
  }
  return task.title.trim() || "Task Block";
}
