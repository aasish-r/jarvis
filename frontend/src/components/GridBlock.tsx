import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import { timeToPixel } from "../lib/timeGrid";
import type { GCalEvent, PlannerTimeBlock } from "../types/api";

interface Props {
  block: PlannerTimeBlock | GCalEvent;
  type: "task" | "gcal";
  gridStartHour?: number;
  onDelete?: (id: string) => void;
}

function getBlockTimes(
  block: PlannerTimeBlock | GCalEvent,
  type: "task" | "gcal",
): { startsAt: string; endsAt: string } {
  if (type === "task") {
    const tb = block as PlannerTimeBlock;
    return { startsAt: tb.starts_at, endsAt: tb.ends_at };
  }
  // GCal event — use start/end fields (ISO strings)
  const ev = block as GCalEvent;
  return {
    startsAt: (ev.start as string) || "",
    endsAt: (ev.end as string) || "",
  };
}

function getBlockTitle(
  block: PlannerTimeBlock | GCalEvent,
  type: "task" | "gcal",
): string {
  if (type === "task") {
    const tb = block as PlannerTimeBlock;
    return tb.tasks?.[0]?.title || tb.notes || "Untitled block";
  }
  const ev = block as GCalEvent;
  return (ev.summary as string) || (ev.title as string) || "Calendar event";
}

function getBlockId(
  block: PlannerTimeBlock | GCalEvent,
  type: "task" | "gcal",
): string {
  if (type === "task") {
    return (block as PlannerTimeBlock).id;
  }
  return (block as GCalEvent).id as string;
}

function formatTimeRange(startsAt: string, endsAt: string): string {
  const formatTime = (t: string) => {
    if (t.includes("T")) {
      return t.split("T")[1].slice(0, 5);
    }
    return t.slice(0, 5);
  };
  return `${formatTime(startsAt)} - ${formatTime(endsAt)}`;
}

export function GridBlock({ block, type, onDelete }: Props) {
  const { startsAt, endsAt } = getBlockTimes(block, type);
  const blockId = getBlockId(block, type);
  const title = getBlockTitle(block, type);

  const topPx = timeToPixel(startsAt);
  const bottomPx = timeToPixel(endsAt);
  const heightPx = Math.max(bottomPx - topPx, 48); // min 1 slot height

  const isTask = type === "task";

  // Only task blocks are draggable
  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: `block-${blockId}`,
      data: { zone: "grid-block", type: "scheduled", block },
      disabled: !isTask,
    });

  const dragStyle = transform
    ? { transform: CSS.Translate.toString(transform) }
    : undefined;

  // Suppress onDelete usage — prop exists for Plan 10-04 wiring
  void onDelete;

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  return (
    <div
      ref={isTask ? setNodeRef : undefined}
      {...(isTask ? listeners : {})}
      {...(isTask ? attributes : {})}
      className={`absolute rounded-md overflow-hidden ${
        isTask
          ? "bg-bg-card border border-accent-gold-pale cursor-pointer group"
          : "bg-[#f8f8f8] border border-[#e8e8e8] cursor-default"
      } ${isDragging ? "opacity-50" : ""}`}
      style={{
        top: topPx,
        height: heightPx,
        left: 52,
        right: 8,
        borderLeftWidth: 3,
        borderLeftColor: isTask
          ? "var(--color-accent-gold)"
          : "#bdbdbd",
        transition: prefersReducedMotion ? "none" : "all 0.15s ease",
        zIndex: isDragging ? 50 : 10,
        ...dragStyle,
      }}
      role="gridcell"
      aria-label={`${title}, ${formatTimeRange(startsAt, endsAt)}`}
    >
      {/* Hover shadow for task blocks */}
      <style>{`
        .group:hover {
          box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08);
          transform: ${prefersReducedMotion ? "none" : "translateY(-1px)"};
        }
      `}</style>

      <div className="p-1.5 h-full flex flex-col justify-center">
        <span
          className={`text-[11px] leading-tight truncate ${
            isTask
              ? "font-medium text-text-primary"
              : "font-normal text-text-muted"
          }`}
        >
          {title}
        </span>
        <span className="text-[10px] text-text-dim mt-0.5">
          {formatTimeRange(startsAt, endsAt)}
        </span>
      </div>
    </div>
  );
}
