/**
 * Shared time-grid utility functions.
 * Used by TimeGrid and GridBlock to ensure consistent time-to-pixel mapping.
 */

/** Convert HH:MM or ISO datetime string to pixel offset from grid top.
 *  Formula: (hour * 96) + (minute / 30 * 48)
 *  - Each hour = 96px (two 48px slots)
 *  - Each 30-min slot = 48px
 */
export function timeToPixel(timeStr: string): number {
  let hours: number;
  let minutes: number;
  if (timeStr.includes("T")) {
    const timePart = timeStr.split("T")[1];
    [hours, minutes] = timePart.split(":").map(Number);
  } else {
    [hours, minutes] = timeStr.split(":").map(Number);
  }
  return hours * 96 + (minutes / 30) * 48;
}

export const MIN_TIME_BLOCK_HEIGHT_PX = 24;

/** The pixel offset of the now line for a local `Date`. */
export function nowToPixel(now: Date): number {
  const time = `${String(now.getHours()).padStart(2, "0")}:${String(
    now.getMinutes(),
  ).padStart(2, "0")}`;
  return timeToPixel(time);
}
