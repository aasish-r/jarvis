/**
 * Column layout for calendar blocks that share a time window.
 *
 * The planner grid paints every block in one lane, so two blocks booked at the
 * same time render pixel-on-pixel on top of each other and their text
 * interleaves. Overlapping blocks are legal (two manual blocks, or a manual
 * block beside a calendar event), so the grid has to lay them out side by side
 * instead of stacking them.
 *
 * This module is pure arithmetic — no React, no clock — so the packing is
 * unit-testable on its own.
 */

/** One block's occupied window, in epoch milliseconds. */
export interface LaneSpan {
  id: string;
  start: number;
  /** May be <= start for a block with no known duration. */
  end: number;
}

/** Where one span sits: its column, and how many columns its overlap group uses. */
export interface LanePlacement {
  lane: number;
  laneCount: number;
}

/** Inline `left`/`right` for a block, ready to spread into a style object. */
export interface LaneInsets {
  left: string;
  right: string;
}

/** Width of the hour-label gutter the blocks sit to the right of. */
export const LANE_GUTTER_PX = 52;
/** Inset between a block and the right edge of the grid. */
export const LANE_RIGHT_INSET_PX = 8;

function shares(value: number): string {
  // Trim float noise so the inline style stays readable and testable.
  return String(Number(value.toFixed(6)));
}

/**
 * Assign each span the lane it should occupy.
 *
 * Spans are ordered by start (then end, then id, so the result is stable no
 * matter what order the caller passes), then packed into the first lane whose
 * last block has already ended. A span with no duration still reserves a
 * sliver, so a running block cannot hide behind one that starts on the same
 * minute.
 *
 * `laneCount` is per **overlap group**, not per day: two blocks that overlap at
 * 08:00 get half each while a block alone at 15:00 stays full width.
 */
export function assignLanes(
  spans: readonly LaneSpan[],
): Map<string, LanePlacement> {
  const ordered = spans
    .map((span) => ({ ...span, end: Math.max(span.end, span.start + 1) }))
    .sort(
      (a, b) => a.start - b.start || a.end - b.end || a.id.localeCompare(b.id),
    );

  // End instant of the last block placed in each lane.
  const laneEnds: number[] = [];
  const placed: Array<LaneSpan & { lane: number }> = [];
  for (const span of ordered) {
    let lane = laneEnds.findIndex((end) => end <= span.start);
    if (lane === -1) {
      lane = laneEnds.push(span.end) - 1;
    } else {
      laneEnds[lane] = span.end;
    }
    placed.push({ ...span, lane });
  }

  const placements = new Map<string, LanePlacement>();
  let group: Array<LaneSpan & { lane: number }> = [];
  let groupEnd = Number.NEGATIVE_INFINITY;

  const flush = () => {
    if (group.length === 0) return;
    const laneCount = Math.max(...group.map((item) => item.lane)) + 1;
    for (const item of group) {
      placements.set(item.id, { lane: item.lane, laneCount });
    }
    group = [];
  };

  for (const item of placed) {
    if (item.start >= groupEnd) {
      flush();
      groupEnd = item.end;
    } else {
      groupEnd = Math.max(groupEnd, item.end);
    }
    group.push(item);
  }
  flush();

  return placements;
}

/**
 * The inline `left`/`right` for a block in `lane` of `laneCount` columns.
 *
 * The gutter and right inset stay fixed; the remaining width is split evenly.
 * A single lane returns the plain pixels the grid used before lanes existed, so
 * non-overlapping days render exactly as they did.
 */
export function laneInsets(
  lane: number,
  laneCount: number,
  {
    gutter = LANE_GUTTER_PX,
    rightInset = LANE_RIGHT_INSET_PX,
  }: { gutter?: number; rightInset?: number } = {},
): LaneInsets {
  const lanes = Math.max(1, Math.floor(laneCount) || 1);
  const index = Math.min(Math.max(Math.floor(lane) || 0, 0), lanes - 1);
  if (lanes === 1) {
    return { left: `${gutter}px`, right: `${rightInset}px` };
  }
  const reserved = gutter + rightInset;
  return {
    left: `calc(${gutter}px + (100% - ${reserved}px) * ${shares(index / lanes)})`,
    right: `calc(${rightInset}px + (100% - ${reserved}px) * ${shares((lanes - index - 1) / lanes)})`,
  };
}
