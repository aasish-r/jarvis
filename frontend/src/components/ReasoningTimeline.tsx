import type { PlannerTaskSummary, ProposedBlock } from "../types/api";
import { TimelineItem } from "./TimelineItem";

interface Props {
  blocks: ProposedBlock[];
  blockStatuses: Record<number, "pending" | "accepted" | "rejected">;
  unscheduledTasks: PlannerTaskSummary[];
  onHoverBlock: (index: number | null) => void;
  highlightedBlockIndex: number | null;
}

export function ReasoningTimeline({
  blocks,
  blockStatuses,
  unscheduledTasks,
  onHoverBlock,
  highlightedBlockIndex,
}: Props) {
  return (
    <div className="flex flex-col">
      <div className="text-[11px] uppercase tracking-wider text-accent-gold font-medium mb-3">
        Schedule reasoning
      </div>
      <div className="overflow-y-auto flex-1">
        {blocks.map((block, index) => {
          const taskTitle = resolveTaskTitle(block, unscheduledTasks);
          const status = blockStatuses[index] ?? "pending";
          return (
            <TimelineItem
              key={index}
              block={block}
              index={index}
              status={status}
              taskTitle={taskTitle}
              onHover={onHoverBlock}
              isHighlighted={highlightedBlockIndex === index}
            />
          );
        })}
      </div>
    </div>
  );
}

function resolveTaskTitle(
  block: ProposedBlock,
  tasks: PlannerTaskSummary[],
): string {
  if (block.task_ids.length > 0) {
    const found = tasks.find((t) => t.id === block.task_ids[0]);
    if (found) return found.title;
  }
  // Fallback to block_type label
  return block.block_type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
