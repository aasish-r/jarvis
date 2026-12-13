import { useState } from "react";
import type {
  SuggestedBlockStatus,
  SuggestedBlockStatuses,
} from "../hooks/useSuggestedPlan";
import { formatTimeRange } from "../lib/plannerSlots";
import { resolveBlockTitle } from "../lib/resolveTaskTitle";
import type { SuggestedBlock, SuggestedPlan } from "../types/planner";
import { ProposedBlock } from "./ProposedBlock";

/**
 * The Planner's suggested-plan surface.
 *
 * A suggestion is a read: ghost blocks appear over the grid and nothing is
 * booked until the user accepts one. Everything about how they appear lives
 * here — which blocks are visible (pending, and allowed by the page's view
 * filter), the hover highlight that couples a block body to its accept/reject
 * controls, the grid placement (delegated to the pure `lib/timeGrid` helpers
 * through `ProposedBlock`), and the single-flight lock that disables every
 * decision control while one suggested write is in flight.
 *
 * The page above supplies the suggestion, the page's view policy, and the
 * accept/reject callbacks; it keeps none of the layer's internals.
 */
export interface SuggestedPlanLayerProps {
  /** The active suggestion, or null when there is nothing to review. */
  plan: SuggestedPlan | null;
  /** Accept/reject state per block index; a missing entry means pending. */
  blockStatuses: SuggestedBlockStatuses;
  /** Indices whose slot write is in flight (writes are single-flight). */
  acceptingBlockIndices: number[];
  /**
   * The page's view policy (e.g. the life-area filter). Blocks it declines are
   * not rendered; omitting it shows every pending block.
   */
  isBlockVisible?: (block: SuggestedBlock, index: number) => boolean;
  onAccept: (index: number) => void | Promise<unknown>;
  onReject: (index: number) => void;
  /** Task titles the ghost blocks display; accepting writes them onto the slot. */
  taskMap?: Record<string, string>;
}

/**
 * The indices that belong on the grid right now: pending (not yet accepted,
 * rejected, or dismissed) and allowed by the page's view filter. Accepted and
 * rejected blocks unmount — the real scheduled block takes over after an
 * accept, and a rejected block handles its own fade-out inside `ProposedBlock`.
 */
function visibleSuggestedBlockIndices(
  plan: SuggestedPlan | null,
  blockStatuses: SuggestedBlockStatuses,
  isBlockVisible?: (block: SuggestedBlock, index: number) => boolean,
): number[] {
  if (!plan) return [];
  const indices: number[] = [];
  plan.blocks.forEach((block, index) => {
    const status: SuggestedBlockStatus = blockStatuses[index] ?? "pending";
    if (status !== "pending") return;
    if (isBlockVisible && !isBlockVisible(block, index)) return;
    indices.push(index);
  });
  return indices;
}

export function SuggestedPlanLayer({
  plan,
  blockStatuses,
  acceptingBlockIndices,
  isBlockVisible,
  onAccept,
  onReject,
  taskMap,
}: SuggestedPlanLayerProps) {
  // Hovering pairs a ghost block's body with its accept/reject controls, so the
  // controls can stay hidden until the block is pointed at.
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const isWriteInFlight = acceptingBlockIndices.length > 0;
  const indices = visibleSuggestedBlockIndices(
    plan,
    blockStatuses,
    isBlockVisible,
  );
  if (!plan || indices.length === 0) return null;

  return (
    <>
      {indices.map((index) => (
        <ProposedBlock
          key={`suggested-${index}`}
          block={plan.blocks[index]}
          index={index}
          status={blockStatuses[index] ?? "pending"}
          onAccept={onAccept}
          onReject={onReject}
          isAccepting={acceptingBlockIndices.includes(index)}
          acceptDisabled={isWriteInFlight}
          onHover={setHoveredIndex}
          isHighlighted={hoveredIndex === index}
          taskMap={taskMap}
        />
      ))}
    </>
  );
}

/**
 * The drag preview for a ghost block, handed to the Planner Workspace's custom
 * `renderOverlay`. A task chip would be misleading once the ghost's window is
 * what moves; this keeps the suggestion's own dashed-card presentation. Nothing
 * is written: dropping re-times the local suggestion only.
 */
export function SuggestedPlanDragOverlay({
  active,
  taskMap,
}: {
  /** The active draggable's `data` from the Workspace drag context. */
  active: Record<string, unknown>;
  taskMap: Record<string, string>;
}) {
  const suggested = active.block as SuggestedBlock | undefined;
  if (!suggested) return null;
  return (
    <div className="rotate-2 shadow-floating">
      <div className="rounded-md border border-dashed border-accent-umber bg-bg-card px-3 py-2">
        <span className="text-body-sm text-text-primary">
          {resolveBlockTitle(suggested, taskMap)}
        </span>
        <span className="ml-2 text-xs text-text-dim">
          {formatTimeRange(suggested.starts_at, suggested.ends_at)}
        </span>
      </div>
    </div>
  );
}
