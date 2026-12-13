import type { BoardCard, BoardZones } from "../../types/whiteboard";
import type { TaskRowState } from "../../ui";

const WEEKDAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];
const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** "Today · Sunday 13 December" from the board's user-local day (`YYYY-MM-DD`). */
export function todayHeading(isoDay: string | undefined): string {
  if (!isoDay) return "Today";
  const [year, month, day] = isoDay.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return `Today · ${WEEKDAYS[date.getUTCDay()]} ${day} ${MONTHS[month - 1]}`;
}

function rankKey(card: BoardCard): number {
  return card.board_rank ?? Number.POSITIVE_INFINITY;
}

/**
 * The one Today list: today's open and skipped cards with the cards crossed off
 * today merged back in their own place. The order is the server's own (rank,
 * then created, then id), so crossing a row off never moves it.
 */
export function orderToday(zones: BoardZones): BoardCard[] {
  return [...zones.today, ...zones.crossed_off].sort((a, b) => {
    if (rankKey(a) !== rankKey(b)) return rankKey(a) < rankKey(b) ? -1 : 1;
    const created = (a.created_at ?? "").localeCompare(b.created_at ?? "");
    if (created !== 0) return created;
    return a.task_id.localeCompare(b.task_id);
  });
}

export function rowState(card: BoardCard): TaskRowState {
  if (card.zone === "crossed_off") return "done";
  if (card.status === "skipped") return "skipped";
  return "open";
}

export function formatEstimate(minutes: number | null): string | null {
  if (minutes === null) return null;
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest === 0 ? `${hours}h` : `${hours}h ${rest}m`;
}

function localTime(iso: string | null): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** The row's quiet line: "Work · Started", "Personal · Skipped", "Home · done 11:40". */
export function rowMeta(card: BoardCard): string {
  const parts: string[] = [card.life_area === "work" ? "Work" : "Personal"];
  const state = rowState(card);
  if (state === "done") {
    const time = localTime(card.completed_at);
    parts.push(time ? `done ${time}` : "done");
  } else if (state === "skipped") {
    parts.push("Skipped");
  } else if (card.status === "in_progress") {
    parts.push("Started");
  }
  if (card.repeat_label) parts.push(card.repeat_label);
  return parts.join(" · ");
}

/** The right-hand note: "2h · carried 1 day"; null when there is nothing to say. */
export function rowNote(card: BoardCard): string | null {
  const parts: string[] = [];
  const estimate = formatEstimate(card.estimated_minutes);
  if (estimate) parts.push(estimate);
  if (card.carried_days > 0 && rowState(card) === "open") {
    parts.push(
      `carried ${card.carried_days} ${card.carried_days === 1 ? "day" : "days"}`,
    );
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}
