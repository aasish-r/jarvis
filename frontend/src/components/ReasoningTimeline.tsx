import { useMemo } from "react";
import type { PlannerTaskSummary, ProposedBlock } from "../types/api";
import { buildTaskMap, resolveBlockTitle } from "../lib/resolveTaskTitle";
import { TimelineItem } from "./TimelineItem";

interface Props {
  blocks: ProposedBlock[];
  blockStatuses: Record<number, "pending" | "accepted" | "rejected">;
  unscheduledTasks: PlannerTaskSummary[];
  visibleProposedBlockIndices?: number[];
  onHoverBlock: (index: number | null) => void;
  highlightedBlockIndex: number | null;
}

export function ReasoningTimeline({
  blocks,
  blockStatuses,
  unscheduledTasks,
  visibleProposedBlockIndices,
  onHoverBlock,
  highlightedBlockIndex,
}: Props) {
  const taskMap = useMemo(() => buildTaskMap(unscheduledTasks), [unscheduledTasks]);
  const visibleBlockIndexSet = useMemo(
    () =>
      visibleProposedBlockIndices
        ? new Set(visibleProposedBlockIndices)
        : null,
    [visibleProposedBlockIndices],
  );

  return (
    <div className="flex flex-col">
      <div className="text-[11px] uppercase tracking-wider text-accent-gold font-medium mb-3">
        Schedule reasoning
      </div>
      <div className="overflow-y-auto flex-1">
        {blocks.map((block, index) => {
          if (visibleBlockIndexSet && !visibleBlockIndexSet.has(index)) {
            return null;
          }
          const taskTitle = resolveBlockTitle(block, taskMap);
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
