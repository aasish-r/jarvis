import type { PlannerTaskSummary, ProposedBlock } from "../types/api";

/**
 * Build a fast id-to-title lookup map from the unscheduled tasks array.
 */
export function buildTaskMap(
  tasks: PlannerTaskSummary[],
): Record<string, string> {
  const map: Record<string, string> = {};
  for (const t of tasks) {
    map[t.id] = t.title;
  }
  return map;
}

/**
 * Resolve the display title for a proposed block.
 *
 * - If the block has task_ids and a matching title exists in the map,
 *   returns the first task title (with "+N more" suffix for multi-task blocks).
 * - Otherwise falls back to a titlecased version of block_type.
 */
export function resolveBlockTitle(
  block: ProposedBlock,
  taskMap: Record<string, string>,
): string {
  if (block.task_ids.length > 0) {
    const firstTitle = taskMap[block.task_ids[0]];
    if (firstTitle) {
      if (block.task_ids.length === 1) {
        return firstTitle;
      }
      return `${firstTitle} +${block.task_ids.length - 1} more`;
    }
  }
  // Fallback: titlecase the block_type
  return block.block_type
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
