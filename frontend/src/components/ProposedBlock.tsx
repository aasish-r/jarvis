import { useState } from "react";
import { resolveBlockTitle } from "../lib/resolveTaskTitle";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import type { ProposedBlock as ProposedBlockType } from "../types/planner";
import { AcceptRejectControls } from "./AcceptRejectControls";
import { LifeAreaChip } from "./LifeAreaChip";

interface Props {
  block: ProposedBlockType;
  index: number;
  status: "pending" | "accepted" | "rejected";
  onAccept: (index: number) => void;
  onReject: (index: number) => void;
  selectedDate: string;
  onHover?: (index: number | null) => void;
  isHighlighted?: boolean;
  taskMap?: Record<string, string>;
}

function formatTimeRange(startsAt: string, endsAt: string): string {
  return `${startsAt.slice(0, 5)} - ${endsAt.slice(0, 5)}`;
}

function getBlockTitle(
  block: ProposedBlockType,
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

export function ProposedBlock({
  block,
  index,
  status,
  onAccept,
  onReject,
  onHover,
  isHighlighted,
  taskMap,
}: Props) {
  const [isHovered, setIsHovered] = useState(false);
  const [animState, setAnimState] = useState<
    "idle" | "accepting" | "accepted" | "rejecting" | "rejected"
  >("idle");

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const topPx = timeToPixel(block.starts_at);
  const bottomPx = timeToPixel(block.ends_at);
  const heightPx = Math.max(bottomPx - topPx, MIN_TIME_BLOCK_HEIGHT_PX);

  const title = getBlockTitle(block, taskMap);
  const timeRange = formatTimeRange(block.starts_at, block.ends_at);
  const lifeArea = block.life_area ?? "personal";
  const lifeAreaBorderColor =
    lifeArea === "personal"
      ? "var(--color-life-personal-text)"
      : lifeArea === "work"
        ? "var(--color-accent-gold)"
        : "var(--color-accent-gold-soft)";

  // Handle accept with animation
  const handleAccept = () => {
    if (prefersReducedMotion) {
      onAccept(index);
      return;
    }
    setAnimState("accepting");
    setTimeout(() => {
      setAnimState("accepted");
      onAccept(index);
    }, 400);
  };

  // Handle reject with animation
  const handleReject = () => {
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

  // Determine visual state
  const isAccepted = status === "accepted" || animState === "accepted";
  const isAccepting = animState === "accepting";
  const isRejecting = animState === "rejecting";

  // Build style based on state
  const getBackgroundStyle = (): React.CSSProperties => {
    if (isAccepted) {
      return { backgroundColor: "var(--color-bg-card)" };
    }
    const opacity = isHovered && !isAccepting ? 0.1 : 0.05;
    return {
      background: `repeating-linear-gradient(-45deg, rgba(200,155,99,${opacity}), rgba(200,155,99,${opacity}) 4px, transparent 4px, transparent 8px)`,
    };
  };

  const getBoxShadow = (): string => {
    if (isAccepting) {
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
      className="absolute rounded-md overflow-hidden"
      style={{
        top: topPx,
        height: heightPx,
        left: 52,
        right: 8,
        borderWidth: 1,
        borderStyle: "solid",
        borderColor: isAccepted
          ? "var(--color-accent-gold-pale)"
          : "var(--color-accent-gold-soft)",
        borderLeftWidth: 3,
        borderLeftColor: lifeAreaBorderColor,
        zIndex: 9,
        opacity: getOpacity(),
        transform: getTransform(),
        boxShadow: getBoxShadow(),
        transition: prefersReducedMotion
          ? "none"
          : "opacity 300ms ease, transform 300ms ease, box-shadow 200ms ease, background 200ms ease",
        ...getBackgroundStyle(),
      }}
      data-block-id={index}
      aria-label={`Proposed: ${title}, ${timeRange}. Press Enter to accept or Delete to reject.`}
      role="gridcell"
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
          handleAccept();
        } else if (
          (e.key === "Delete" || e.key === "Backspace") &&
          status === "pending"
        ) {
          handleReject();
        }
      }}
      tabIndex={0}
    >
      {/* AI badge or accepted checkmark */}
      {isAccepted ? (
        <div
          className="absolute top-1 right-1 text-label font-medium tracking-wider bg-accent-gold text-white rounded-sm px-1 leading-tight"
          style={{
            boxShadow: "var(--shadow-sm, 0 1px 3px rgba(45,42,38,0.06))",
          }}
        >
          &#10003;
        </div>
      ) : (
        <div
          className="absolute top-1 right-1 text-label font-medium tracking-wider bg-accent-gold text-white rounded-sm px-1 leading-tight"
          style={{
            boxShadow: "var(--shadow-sm, 0 1px 3px rgba(45,42,38,0.06))",
          }}
        >
          AI
        </div>
      )}

      {/* Content */}
      <div className="p-1.5 h-full flex flex-col justify-center relative pr-8">
        <span className="text-label font-medium text-text-primary leading-tight truncate">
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

      {/* Accept/Reject controls — only for pending blocks */}
      {status === "pending" && !isAccepting && !isRejecting && (
        <AcceptRejectControls
          onAccept={handleAccept}
          onReject={handleReject}
          visible={isHovered}
        />
      )}
    </div>
  );
}
