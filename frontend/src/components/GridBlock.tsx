import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import { useCallback, useEffect, useRef, useState } from "react";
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
  onUpdate?: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onFinishFocus?: (id: string) => void;
  isFinishingFocus?: boolean;
  finishFocusError?: boolean;
  openEditor?: boolean;
  onFinishedEditorClosed?: () => void;
  now?: Date;
}

function getBlockTimes(
  block: PlannerTimeBlock | GCalEvent,
  type: "task" | "gcal",
): { startsAt: string; endsAt: string | null } {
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

function isPlannerBlock(type: "task" | "gcal"): type is "task" {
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

function formatElapsed(startsAt: string, now: Date): string {
  const seconds = Math.max(0, Math.floor((now.getTime() - new Date(startsAt).getTime()) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function formatMinutes(seconds: number): string {
  return `${Math.round(seconds / 60)}m`;
}

function RealityOverlay({ block }: { block: PlannerTimeBlock }) {
  const reality = block.reality;
  if (!reality) return null;

  const startMs = new Date(block.starts_at).getTime();
  const endMs = new Date(block.ends_at ?? block.starts_at).getTime();
  const durationMs = Math.max(1, endMs - startMs);
  const positionPercent = (iso: string) =>
    ((new Date(iso).getTime() - startMs) / durationMs) * 100;

  return (
    <>
      <div className="absolute inset-0 rounded-md bg-accent-blue/30" />
      {reality.opens
        .filter((open) => open.big)
        .map((open, index) => (
          <div
            key={`reality-stripe-${index}`}
            data-testid="reality-stripe"
            className="absolute left-0 right-0"
            style={{
              top: `${positionPercent(open.at)}%`,
              height: `${(open.duration_seconds * 1000 * 100) / durationMs}%`,
              backgroundImage:
                "repeating-linear-gradient(45deg, rgba(224,108,60,0.32) 0 5px, rgba(224,108,60,0.14) 5px 10px)",
            }}
          />
        ))}
      {reality.opens.map((open, index) => (
        <div
          key={`reality-tick-${index}`}
          data-testid="reality-tick"
          className="absolute top-0 h-[14px] w-[2px] rounded-b-sm bg-accent-gold"
          style={{ left: `${positionPercent(open.at)}%` }}
        />
      ))}
      <div
        data-testid="reality-chip"
        className="absolute top-1 right-1 z-20 w-[110px] rounded-md border border-border-subtle bg-white/85 px-2 py-1 text-left"
      >
        <div className="text-[8px] uppercase tracking-wide text-text-muted">
          Time lost
        </div>
        <div className="text-base leading-none font-bold text-accent-gold">
          {formatMinutes(reality.total_lost_seconds)}
        </div>
        <div className="mt-1 border-t border-border-subtle pt-1 text-[9px] text-text-muted">
          ruptures ({reality.total_opens})
        </div>
        <div className="flex justify-between text-[9px] text-text-muted">
          <span>small &lt;5m</span>
          <b className="text-text-primary">
            {reality.small_count} {formatMinutes(reality.small_seconds)}
          </b>
        </div>
        <div className="flex justify-between text-[9px] text-text-muted">
          <span>big ≥5m</span>
          <b className="text-text-primary">
            {reality.big_count} {formatMinutes(reality.big_seconds)}
          </b>
        </div>
      </div>
    </>
  );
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
  onFinishFocus,
  isFinishingFocus = false,
  finishFocusError = false,
  openEditor = false,
  onFinishedEditorClosed,
  now = new Date(),
}: Props) {
  const { startsAt, endsAt: persistedEndsAt } = getBlockTimes(block, type);
  const blockId = getBlockId(block, type);
  const title = getBlockTitle(block, type);
  const isTask = type === "task";
  const blockTypeLabel = isPlannerBlock(type)
    ? formatBlockType(block as PlannerTimeBlock)
    : null;
  const plannerBlock = isPlannerBlock(type)
    ? (block as PlannerTimeBlock)
    : null;
  const lifeArea =
    plannerBlock?.life_area ?? (isPlannerBlock(type) ? "personal" : undefined);
  const status = plannerBlock?.status ?? "planned";
  const isRunning = status === "in_progress";
  const endsAt = isRunning ? now.toISOString() : persistedEndsAt ?? startsAt;
  const statusLabel =
    status === "done" ? "Done" : status === "missed" ? "Missed" : null;
  const isResolved =
    status === "done" || status === "missed" || status === "cancelled";
  const titleClassName =
    status === "missed"
      ? "line-through text-text-dim"
      : isResolved
        ? "text-text-dim"
        : isTask
          ? "font-medium text-text-primary"
          : "font-normal text-text-muted";

  const topPx = timeToPixel(startsAt);
  const bottomPx = timeToPixel(endsAt);
  const heightPx = Math.max(bottomPx - topPx, MIN_TIME_BLOCK_HEIGHT_PX);

  const [isHovered, setIsHovered] = useState(false);
  const [isFlyingBack, setIsFlyingBack] = useState(false);
  const [showEditor, setShowEditor] = useState(false);
  const [editorRect, setEditorRect] = useState<{
    top: number;
    bottom: number;
    left: number;
    width: number;
  } | null>(null);
  const blockRef = useRef<HTMLDivElement>(null);
  const pointerDownPos = useRef<{ x: number; y: number } | null>(null);
  const autoOpenedRef = useRef(false);

  // Only task blocks are draggable
  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: `block-${blockId}`,
      data: { zone: "grid-block", type: "scheduled", block },
      disabled: !isTask || isRunning,
    });

  const dragStyle = transform
    ? { transform: CSS.Translate.toString(transform) }
    : undefined;

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const handleDelete = useCallback(() => {
    if (isRunning) return;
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
  }, [onDelete, blockId, prefersReducedMotion, isRunning]);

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
    if (isRunning) return;
    pointerDownPos.current = { x: e.clientX, y: e.clientY };
    if (dragPointerDown) dragPointerDown(e);
  };

  const handleClick = (e: React.MouseEvent) => {
    if (!isTask || isRunning) return;
    // If drag occurred (pointer moved more than 6px), don't open editor
    if (isDragging) return;
    if (pointerDownPos.current) {
      const dx = e.clientX - pointerDownPos.current.x;
      const dy = e.clientY - pointerDownPos.current.y;
      if (Math.sqrt(dx * dx + dy * dy) > 6) return;
    }
    // Position the editor relative to the block using fixed screen coordinates
    if (blockRef.current) {
      const rect = blockRef.current.getBoundingClientRect();
      setEditorRect({
        top: rect.top,
        bottom: rect.bottom,
        left: rect.left,
        width: rect.width,
      });
      setShowEditor(true);
    }
  };

  useEffect(() => {
    if (!openEditor) {
      autoOpenedRef.current = false;
      return;
    }
    if (autoOpenedRef.current || isRunning || !blockRef.current) return;
    const rect = blockRef.current.getBoundingClientRect();
    setEditorRect({ top: rect.top, bottom: rect.bottom, left: rect.left, width: rect.width });
    setShowEditor(true);
    autoOpenedRef.current = true;
  }, [isRunning, openEditor]);

  return (
    <div
      ref={(node) => {
        if (isTask) setNodeRef(node);
        (blockRef as React.MutableRefObject<HTMLDivElement | null>).current =
          node;
      }}
      {...(isTask && !isRunning ? attributes : {})}
      className={`absolute rounded-md overflow-hidden ${
        isTask
          ? `bg-bg-card border border-accent-gold-pale group ${
            isRunning ? "cursor-default" : isDragging ? "cursor-grabbing" : "cursor-grab"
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
      onPointerDown={isTask && !isRunning ? handlePointerDown : undefined}
      onClick={isTask && !isRunning ? handleClick : undefined}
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
        {plannerBlock &&
        !isRunning &&
        (plannerBlock.block_type === "focus" ||
          plannerBlock.block_type === "task") ? (
          <RealityOverlay block={plannerBlock} />
        ) : null}
        <div className="flex min-w-0 items-center gap-1.5">
          <span
            className={`relative z-10 min-w-0 flex-1 truncate text-[11px] leading-tight ${titleClassName}`}
          >
            {title}
          </span>
          {statusLabel && (
            <span
              aria-label={statusLabel}
              className="relative z-10 shrink-0 text-[10px] text-text-dim"
            >
              {status === "done" ? "✓" : "×"}
            </span>
          )}
        </div>
        <div
          className={`relative z-10 mt-0.5 flex min-w-0 items-center gap-1.5 ${
            isResolved ? "opacity-80" : ""
          }`}
        >
          {blockTypeLabel && (
            <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wide text-text-muted">
              {blockTypeLabel}
            </span>
          )}
          {lifeArea && <LifeAreaChip lifeArea={lifeArea} />}
        </div>
        {/* Goal pill — task blocks only */}
        {isTask && plannerBlock?.goal && heightPx >= 60 && (
          <div className="relative z-10 mt-0.5 flex min-w-0 items-center">
            <span className="inline-flex max-w-full items-center truncate rounded-full bg-accent-gold/15 px-1.5 py-0.5 text-[9px] font-medium text-accent-gold-dark">
              {plannerBlock.goal.name}
            </span>
          </div>
        )}
        {/* Task chips — task blocks only */}
        {isTask &&
          plannerBlock &&
          plannerBlock.tasks.length > 0 &&
          heightPx >= 80 && (
            <div className="relative z-10 mt-0.5 flex min-w-0 flex-wrap items-center gap-0.5">
              {plannerBlock.tasks.slice(0, 2).map((task) => (
                <span
                  key={task.id}
                  className="inline-flex max-w-[100px] items-center truncate rounded bg-bg-chip px-1 py-0.5 text-[9px] text-text-primary"
                >
                  {task.title}
                </span>
              ))}
              {plannerBlock.tasks.length > 2 && (
                <span className="text-[9px] text-text-dim">
                  +{plannerBlock.tasks.length - 2}
                </span>
              )}
            </div>
          )}
        <span className="relative z-10 mt-0.5 text-[10px] text-text-dim">
          {isRunning ? formatElapsed(startsAt, now) : formatTimeRange(startsAt, endsAt)}
        </span>

        {isRunning && onFinishFocus && (
          <div className="relative z-10 mt-1 flex items-center gap-1">
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                onFinishFocus(blockId);
              }}
              disabled={isFinishingFocus}
              className="rounded border border-accent-gold bg-bg-card px-1.5 py-0.5 text-[9px] font-medium text-text-primary disabled:cursor-wait disabled:opacity-60"
            >
              {isFinishingFocus ? "Ending..." : "End focus"}
            </button>
            {finishFocusError && <span className="text-[9px] text-accent-red">Couldn&apos;t end focus. Try again.</span>}
          </div>
        )}

        {/* Delete icon — visible on hover, task blocks only */}
        {isTask && !isRunning && isHovered && !isFlyingBack && (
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
      {isTask && !isRunning && (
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
        !isRunning &&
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
                return onUpdate(id, data);
              } else if (data.ends_at && onResize) {
                return onResize(id, data.ends_at);
              }
            }}
            onDelete={handleDelete}
            onClose={() => {
              setShowEditor(false);
              if (openEditor) onFinishedEditorClosed?.();
            }}
          />,
          document.body,
        )}
    </div>
  );
}
