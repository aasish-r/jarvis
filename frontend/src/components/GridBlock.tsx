import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import { useCallback, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import { LifeAreaChip } from "./LifeAreaChip";
import type {
  Goal,
  GCalEvent,
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotUpdateRequest,
} from "../types/api";
import { ResizeHandle } from "./ResizeHandle";
import { SlotEditor } from "./SlotEditor";

interface Props {
  block: PlannerTimeBlock | GCalEvent;
  type: "task" | "gcal";
  gridStartHour?: number;
  tasks?: PlannerTaskSummary[];
  goals?: Goal[];
  otherLinkedIds?: Set<string>;
  onDelete?: (id: string) => void;
  onResize?: (id: string, newEndsAt: string) => void;
  onUpdate?: (id: string, data: SlotUpdateRequest) => void;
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
    return tb.title;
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

function isPlannerBlock(
  type: "task" | "gcal",
): type is "task" {
  return type === "task";
}

function formatBlockType(block: PlannerTimeBlock): string {
  return block.block_type
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function lifeAreaBorderColor(lifeArea?: PlannerTimeBlock["life_area"]): string {
  if (lifeArea === "personal") return "#5e7056";
  if (lifeArea === "work") return "var(--color-accent-gold)";
  return "#bdbdbd";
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

export function GridBlock({
  block,
  type,
  tasks: linkableTasks = [],
  goals = [],
  otherLinkedIds,
  onDelete,
  onResize,
  onUpdate,
}: Props) {
  const { startsAt, endsAt } = getBlockTimes(block, type);
  const blockId = getBlockId(block, type);
  const title = getBlockTitle(block, type);
  const blockTypeLabel = isPlannerBlock(type)
    ? formatBlockType(block as PlannerTimeBlock)
    : null;
  const lifeArea = isPlannerBlock(type)
    ? (block as PlannerTimeBlock).life_area ?? "personal"
    : undefined;

  const topPx = timeToPixel(startsAt);
  const bottomPx = timeToPixel(endsAt);
  const heightPx = Math.max(bottomPx - topPx, MIN_TIME_BLOCK_HEIGHT_PX);

  const isTask = type === "task";
  const [isHovered, setIsHovered] = useState(false);
  const [isFlyingBack, setIsFlyingBack] = useState(false);
  const [showEditor, setShowEditor] = useState(false);
  const [editorRect, setEditorRect] = useState<{
    top: number;
    left: number;
    width: number;
  } | null>(null);
  const blockRef = useRef<HTMLDivElement>(null);
  const pointerDownPos = useRef<{ x: number; y: number } | null>(null);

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

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const handleDelete = useCallback(() => {
    if (!onDelete) return;

    if (prefersReducedMotion) {
      // Skip animation, delete immediately
      onDelete(blockId);
      return;
    }

    // Play fly-back animation then delete
    setIsFlyingBack(true);
    setTimeout(() => {
      onDelete(blockId);
    }, 200);
  }, [onDelete, blockId, prefersReducedMotion]);

  const handleResizeUpdate = useCallback(
    (id: string, next: { starts_at?: string; ends_at?: string }) => {
      if (onUpdate) {
        onUpdate(id, next);
      } else if (onResize && next.ends_at) {
        onResize(id, next.ends_at);
      }
    },
    [onUpdate, onResize],
  );

  const dragPointerDown = listeners?.onPointerDown;
  const handlePointerDown = (e: React.PointerEvent) => {
    pointerDownPos.current = { x: e.clientX, y: e.clientY };
    if (dragPointerDown) dragPointerDown(e);
  };

  const handleClick = (e: React.MouseEvent) => {
    if (!isTask) return;
    // If drag occurred (pointer moved more than 6px), don't open editor
    if (isDragging) return;
    if (pointerDownPos.current) {
      const dx = e.clientX - pointerDownPos.current.x;
      const dy = e.clientY - pointerDownPos.current.y;
      if (Math.sqrt(dx * dx + dy * dy) > 6) return;
    }
    // Position the editor below the block using fixed screen coordinates
    if (blockRef.current) {
      const rect = blockRef.current.getBoundingClientRect();
      setEditorRect({
        top: rect.bottom + 4,
        left: rect.left,
        width: rect.width,
      });
      setShowEditor(true);
    }
  };

  return (
    <div
      ref={(node) => {
        if (isTask) setNodeRef(node);
        (blockRef as React.MutableRefObject<HTMLDivElement | null>).current =
          node;
      }}
      {...(isTask ? attributes : {})}
      className={`absolute rounded-md overflow-hidden ${
        isTask
          ? `bg-bg-card border border-accent-gold-pale group ${
              isDragging ? "cursor-grabbing" : "cursor-grab"
            }`
          : "bg-[#f8f8f8] border border-[#e8e8e8] cursor-default"
      } ${isDragging ? "opacity-50" : ""} ${isFlyingBack ? "animate-flyback" : ""}`}
      style={{
        top: topPx,
        height: heightPx,
        left: 52,
        right: 8,
        borderLeftWidth: 3,
        borderLeftColor: isTask ? lifeAreaBorderColor(lifeArea) : "#bdbdbd",
        transition: prefersReducedMotion ? "none" : "all 0.15s ease",
        zIndex: isDragging ? 50 : 10,
        ...dragStyle,
      }}
      role="gridcell"
      aria-label={`${title}, ${formatTimeRange(startsAt, endsAt)}`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onPointerDown={isTask ? handlePointerDown : undefined}
      onClick={isTask ? handleClick : undefined}
    >
      {/* Fly-back animation keyframes */}
      <style>{`
        @keyframes flyback {
          from { opacity: 1; transform: translateX(0) scale(1); }
          to { opacity: 0; transform: translateX(-100px) scale(0.8); }
        }
        .animate-flyback {
          animation: flyback 200ms ease-out forwards;
        }
        .group:hover {
          box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08);
          transform: ${prefersReducedMotion ? "none" : "translateY(-1px)"};
        }
      `}</style>

      <div className="p-1.5 h-full flex flex-col justify-center relative overflow-hidden">
        <div className="flex min-w-0 items-center gap-1.5">
          <span
            className={`min-w-0 flex-1 truncate text-[11px] leading-tight ${
              isTask
                ? "font-medium text-text-primary"
                : "font-normal text-text-muted"
            }`}
          >
            {title}
          </span>
        </div>
        <div className="mt-0.5 flex min-w-0 items-center gap-1.5">
          {blockTypeLabel && (
            <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wide text-text-muted">
              {blockTypeLabel}
            </span>
          )}
          {lifeArea && <LifeAreaChip lifeArea={lifeArea} />}
        </div>
        {/* Goal pill — task blocks only */}
        {isTask && (block as PlannerTimeBlock).goal && heightPx >= 60 && (
          <div className="mt-0.5 flex min-w-0 items-center">
            <span className="inline-flex items-center rounded-full bg-accent-gold/15 px-1.5 py-0.5 text-[9px] font-medium text-accent-gold-dark truncate max-w-full">
              {(block as PlannerTimeBlock).goal!.name}
            </span>
          </div>
        )}
        {/* Task chips — task blocks only */}
        {isTask && (block as PlannerTimeBlock).tasks.length > 0 && heightPx >= 80 && (
          <div className="mt-0.5 flex min-w-0 flex-wrap items-center gap-0.5">
            {(block as PlannerTimeBlock).tasks.slice(0, 2).map((task) => (
              <span
                key={task.id}
                className="inline-flex items-center rounded bg-bg-chip px-1 py-0.5 text-[9px] text-text-primary truncate max-w-[100px]"
              >
                {task.title}
              </span>
            ))}
            {(block as PlannerTimeBlock).tasks.length > 2 && (
              <span className="text-[9px] text-text-dim">
                +{(block as PlannerTimeBlock).tasks.length - 2}
              </span>
            )}
          </div>
        )}
        <span className="text-[10px] text-text-dim mt-0.5">
          {formatTimeRange(startsAt, endsAt)}
        </span>

        {/* Delete icon — visible on hover, task blocks only */}
        {isTask && isHovered && !isFlyingBack && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              handleDelete();
            }}
            className="absolute top-1 right-1 w-4 h-4 flex items-center justify-center rounded text-text-dim hover:text-accent-red transition-colors"
            aria-label="Remove from schedule"
          >
            <svg
              width="10"
              height="10"
              viewBox="0 0 10 10"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
            >
              <line x1="2" y1="2" x2="8" y2="8" />
              <line x1="8" y1="2" x2="2" y2="8" />
            </svg>
          </button>
        )}
      </div>

      {/* Resize handles — task blocks only */}
      {isTask && (
        <>
          <ResizeHandle
            blockId={blockId}
            startsAt={startsAt}
            endsAt={endsAt}
            edge="top"
            onResize={handleResizeUpdate}
          />
          <ResizeHandle
            blockId={blockId}
            startsAt={startsAt}
            endsAt={endsAt}
            edge="bottom"
            onResize={handleResizeUpdate}
          />
        </>
      )}

      {/* Slot duration editor popover — rendered via portal to escape overflow-hidden */}
              {isTask &&
        showEditor &&
        editorRect &&
        createPortal(
          <SlotEditor
            block={block as PlannerTimeBlock}
            anchorRect={editorRect}
            tasks={linkableTasks}
            goals={goals}
            otherLinkedIds={otherLinkedIds}
            onUpdate={(id, data) => {
              if (onUpdate) {
                onUpdate(id, data);
              } else if (data.ends_at && onResize) {
                onResize(id, data.ends_at);
              }
            }}
            onDelete={handleDelete}
            onClose={() => setShowEditor(false)}
          />,
          document.body,
        )}
    </div>
  );
}
