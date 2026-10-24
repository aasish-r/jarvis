import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import { useRef, useState } from "react";
import { resolveBlockTitle } from "../lib/resolveTaskTitle";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import type { SuggestedBlock } from "../types/planner";
import { AcceptRejectControls } from "./AcceptRejectControls";
import { LifeAreaChip } from "./LifeAreaChip";

interface Props {
  block: SuggestedBlock;
  index: number;
  status: "pending" | "accepted" | "rejected";
  onAccept: (index: number) => void | Promise<unknown>;
  onReject: (index: number) => void;
  onHover?: (index: number | null) => void;
  isHighlighted?: boolean;
  taskMap?: Record<string, string>;
  /** This block's slot write is in flight right now. */
  isAccepting?: boolean;
  /** Any suggested-plan write is in flight; accept/reject controls are locked. */
  acceptDisabled?: boolean;
}

/** Ghost blocks shorter than this get one clipped line and a flat control row. */
const COMPACT_BLOCK_HEIGHT_PX = 56;

function formatTimeRange(startsAt: string, endsAt: string): string {
  return `${startsAt.slice(0, 5)} - ${endsAt.slice(0, 5)}`;
}

function getBlockTitle(
  block: SuggestedBlock,
  taskMap?: Record<string, string>,
): string {
  if (taskMap) {
    return resolveBlockTitle(block, taskMap);
  }
  // Defensive fallback when taskMap is not provided: show block_type titlecased
  return block.block_type
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

/**
 * A greyed ghost block from the board handoff suggestion.
 *
 * The visible body is a separate, clipped layer from the Accept/Reject
 * controls: a short block's content must not spill into the next block, while
 * its controls must stay inside the block box so they are reliably clickable
 * (no clipping by the grid rows or the proposal note — QA round 4 F-09).
 *
 * Accepting is a real write: the ✓ only appears once the parent has confirmed
 * the slot (`status === "accepted"`), never from this component's local
 * animation. A local single-flight guard stops the click + Enter double path
 * from submitting the same block twice.
 */
export function ProposedBlock({
  block,
  index,
  status,
  onAccept,
  onReject,
  onHover,
  isHighlighted,
  taskMap,
  isAccepting = false,
  acceptDisabled = false,
}: Props) {
  const [isHovered, setIsHovered] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [animState, setAnimState] = useState<
    "idle" | "accepting" | "rejecting" | "rejected"
  >("idle");
  const submittingRef = useRef(false);

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Controls are locked while any suggested-plan write is in flight, so a
  // second accept cannot race the first one (the hook enforces the same rule).
  const controlsDisabled = acceptDisabled || isAccepting || isSubmitting;

  // A suggestion is movable: the user can accept the task at another time by
  // dragging the ghost block to a slot first. The drag only re-times local
  // suggestion state; nothing is booked until the user accepts (see Planner's
  // `moveSuggestedBlock` wiring).
  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: `suggested-${index}`,
      data: { zone: "suggested", type: "suggested", index, block },
      disabled: status !== "pending" || controlsDisabled,
    });
  const dragTransform = transform
    ? CSS.Translate.toString(transform)
    : undefined;

  const topPx = timeToPixel(block.starts_at);
  const bottomPx = timeToPixel(block.ends_at);
  const heightPx = Math.max(bottomPx - topPx, MIN_TIME_BLOCK_HEIGHT_PX);
  const isShort = heightPx < COMPACT_BLOCK_HEIGHT_PX;

  const title = getBlockTitle(block, taskMap);
  const timeRange = formatTimeRange(block.starts_at, block.ends_at);
  const lifeArea = block.life_area ?? "personal";
  const lifeAreaBorderColor =
    lifeArea === "personal"
      ? "var(--color-life-personal-text)"
      : lifeArea === "work"
        ? "var(--color-accent-gold)"
        : "var(--color-accent-gold-soft)";

  // Handle accept with animation. The decision is reported to the parent, which
  // owns the write; the ✓ comes from `status`, so a failed write leaves the
  // block pending and visibly unaccepted.
  const handleAccept = async () => {
    if (status !== "pending" || controlsDisabled || submittingRef.current) {
      return;
    }
    submittingRef.current = true;
    setIsSubmitting(true);
    try {
      if (!prefersReducedMotion) {
        setAnimState("accepting");
        await new Promise((resolve) => setTimeout(resolve, 400));
      }
      await onAccept(index);
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
      setAnimState("idle");
    }
  };

  // Handle reject with animation
  const handleReject = () => {
    if (status !== "pending" || controlsDisabled) return;
    if (prefersReducedMotion) {
      onReject(index);
      return;
    }
    setAnimState("rejecting");
    setTimeout(() => {
      setAnimState("rejected");
      onReject(index);
    }, 300);
  };

  // Don't render rejected blocks after animation
  if (
    animState === "rejected" ||
    (status === "rejected" && animState === "idle")
  ) {
    return null;
  }

  // Determine visual state. `isAccepted` is parent-confirmed only — never the
  // local animation — so the checkmark means the slot really exists.
  const isAccepted = status === "accepted";
  const edgeColor = isAccepted
    ? "var(--color-accent-gold-pale)"
    : "var(--color-accent-gold-soft)";
  const showAcceptingGlow = isAccepting || animState === "accepting";
  const isRejecting = animState === "rejecting";
  const showControls =
    status === "pending" && !showAcceptingGlow && !isRejecting;

  // Build style based on state
  const getBackgroundStyle = (): React.CSSProperties => {
    if (isAccepted) {
      return { backgroundColor: "var(--color-bg-card)" };
    }
    const opacity = isHovered && !showAcceptingGlow ? 0.1 : 0.05;
    return {
      background: `repeating-linear-gradient(-45deg, rgba(200,155,99,${opacity}), rgba(200,155,99,${opacity}) 4px, transparent 4px, transparent 8px)`,
    };
  };

  const getBoxShadow = (): string => {
    if (showAcceptingGlow) {
      return "0 0 0 4px rgba(34,197,94,0.2)";
    }
    if (isHighlighted) {
      return "0 0 0 2px var(--color-accent-gold)";
    }
    if (isHovered && !isAccepted) {
      return "0 2px 8px rgba(200, 155, 99, 0.12)";
    }
    return "none";
  };

  const getTransform = (): string => {
    if (isRejecting) {
      return "translateX(10px) scale(0.95)";
    }
    return "none";
  };

  const getOpacity = (): number => {
    if (isRejecting) return 0;
    return 1;
  };

  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      className={`absolute ${
        status === "pending" && !controlsDisabled
          ? isDragging
            ? "cursor-grabbing"
            : "cursor-grab"
          : ""
      }`}
      style={{
        top: topPx,
        height: heightPx,
        left: 52,
        right: 8,
        zIndex: isDragging ? 50 : 9,
        opacity: isDragging ? 0.6 : getOpacity(),
        transform: isDragging ? dragTransform : getTransform(),
        transition:
          isDragging || prefersReducedMotion
            ? "none"
            : "opacity 300ms ease, transform 300ms ease",
      }}
      data-block-id={index}
      aria-label={`Suggested: ${title}, ${timeRange}. Drag to move, press Enter to accept or Delete to reject.`}
      role="gridcell"
      tabIndex={0}
      onMouseEnter={() => {
        setIsHovered(true);
        onHover?.(index);
      }}
      onMouseLeave={() => {
        setIsHovered(false);
        onHover?.(null);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter" && status === "pending") {
          if (!controlsDisabled) void handleAccept();
        } else if (
          (e.key === "Delete" || e.key === "Backspace") &&
          status === "pending"
        ) {
          if (!controlsDisabled) handleReject();
        }
      }}
    >
      {/* Visible body — clipped so short blocks never spill into the next one */}
      <div
        className="absolute inset-0 rounded-md overflow-hidden"
        style={{
          borderWidth: 1,
          borderStyle: "solid",
          // Longhand colours only: mixing `borderColor` with `borderLeftColor`
          // trips React's shorthand/non-shorthand dev warning on re-render.
          borderTopColor: edgeColor,
          borderRightColor: edgeColor,
          borderBottomColor: edgeColor,
          borderLeftWidth: 3,
          borderLeftColor: lifeAreaBorderColor,
          boxShadow: getBoxShadow(),
          transition: prefersReducedMotion
            ? "none"
            : "box-shadow 200ms ease, background 200ms ease",
          ...getBackgroundStyle(),
        }}
      >
        {/* Accepted checkmark (ghost blocks never carry an "AI" badge) */}
        {isAccepted && (
          <div
            className="absolute top-1 right-1 text-label font-medium tracking-wider bg-accent-gold text-white rounded-sm px-1 leading-tight"
            style={{
              boxShadow: "var(--shadow-sm, 0 1px 3px rgba(45,42,38,0.06))",
            }}
          >
            &#10003;
          </div>
        )}

        {isShort ? (
          // Short blocks (10–30 min) show one clipped line: title + time only.
          <div className="flex h-full min-w-0 items-center gap-1.5 px-1.5 pr-16">
            <span className="min-w-0 truncate text-label font-medium leading-tight text-text-primary">
              {title}
            </span>
            <span className="shrink-0 whitespace-nowrap text-tiny leading-tight text-text-dim">
              {timeRange}
            </span>
          </div>
        ) : (
          // Tall blocks keep the full presentation, still clipped by the body.
          <div className="flex h-full min-w-0 flex-col justify-center p-1.5 pr-8">
            <span className="text-label font-medium leading-tight text-text-primary truncate">
              {title}
            </span>
            <div className="mt-0.5 flex min-w-0 items-center gap-1.5">
              <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-micro font-medium uppercase tracking-wide text-text-muted">
                {block.block_type.replace(/_/g, " ")}
              </span>
              <div className="min-w-0">
                <LifeAreaChip lifeArea={lifeArea} />
              </div>
            </div>
            <span className="text-tiny text-text-dim mt-0.5">{timeRange}</span>
          </div>
        )}
      </div>

      {/* Accept/Reject controls — a sibling of the clipped body, inside the
          block box at every block height, so nothing can intercept the click.
          They are locked (not hidden) while a suggested-plan write is in
          flight so the user sees the decision is being applied. */}
      {showControls && (
        <AcceptRejectControls
          onAccept={handleAccept}
          onReject={handleReject}
          visible={isHovered}
          disabled={controlsDisabled}
          orientation={isShort ? "horizontal" : "vertical"}
        />
      )}
    </div>
  );
}
