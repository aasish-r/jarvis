import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cadenceLabel } from "../lib/recurrence";
import { formatElapsed, formatTimeRange } from "../lib/plannerSlots";
import {
  blockEnd,
  canComplete as canCompleteSlot,
  canDrag,
  canEdit,
  isResolved as isResolvedSlot,
  isRunning as isRunningSlot,
} from "../lib/slotStatus";
import { laneInsets } from "../lib/blockLanes";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import { Chip } from "../ui";
import { LifeAreaChip } from "./LifeAreaChip";
import type { GoalResponse } from "../types/goals";
import type {
  GCalEvent,
  RecurrenceScope,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";
import { ResizeHandle } from "./ResizeHandle";
import { SlotEditor } from "./SlotEditor";

interface Props {
  block: TimeBlockOut | GCalEvent;
  type: "task" | "gcal";
  gridStartHour?: number;
  tasks?: TaskSummaryOut[];
  goals?: GoalResponse[];
  otherLinkedIds?: Set<string>;
  onDelete?: (id: string, scope?: RecurrenceScope) => void;
  onResize?: (id: string, newEndsAt: string) => void;
  onUpdate?: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onComplete?: (id: string) => void;
  /** Opens the resolution sheet for an ended, unresolved block (#208). */
  onResolve?: (block: TimeBlockOut) => void;
  openEditor?: boolean;
  onFinishedEditorClosed?: () => void;
  now?: Date;
  /** Column this block occupies when another block shares its window. */
  lane?: number;
  /** Columns in this block's overlap group; 1 means full width. */
  laneCount?: number;
}

function getBlockTimes(
  block: TimeBlockOut | GCalEvent,
  type: "task" | "gcal",
): { startsAt: string; endsAt: string | null } {
  if (type === "task") {
    const tb = block as TimeBlockOut;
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
  block: TimeBlockOut | GCalEvent,
  type: "task" | "gcal",
): string {
  if (type === "task") {
    const tb = block as TimeBlockOut;
    return tb.title;
  }
  const ev = block as GCalEvent;
  return (ev.summary as string) || (ev.title as string) || "Calendar event";
}

function getBlockId(
  block: TimeBlockOut | GCalEvent,
  type: "task" | "gcal",
): string {
  if (type === "task") {
    return (block as TimeBlockOut).id;
  }
  return (block as GCalEvent).id as string;
}

function isPlannerBlock(type: "task" | "gcal"): type is "task" {
  return type === "task";
}

function formatBlockType(block: TimeBlockOut): string {
  return block.block_type
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function lifeAreaBorderColor(lifeArea?: TimeBlockOut["life_area"]): string {
  if (lifeArea === "personal") return "var(--color-life-personal-text)";
  if (lifeArea === "work") return "var(--color-accent-gold)";
  return "#bdbdbd";
}

function formatMinutes(seconds: number): string {
  return `${Math.round(seconds / 60)}m`;
}

function RealityOverlay({ block }: { block: TimeBlockOut }) {
  const reality = block.reality;
  if (!reality) return null;

  const startMs = new Date(block.starts_at).getTime();
  const endMs = new Date(block.ends_at ?? block.starts_at).getTime();
  const durationMs = Math.max(1, endMs - startMs);
  const positionPercent = (iso: string) =>
    ((new Date(iso).getTime() - startMs) / durationMs) * 100;

  return (
    <>
      <div className="absolute inset-0 rounded-md bg-accent-red/10" />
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
        <div className="text-micro uppercase tracking-wide text-text-muted">
          Time lost
        </div>
        <div className="text-base leading-none font-bold text-accent-gold">
          {formatMinutes(reality.total_lost_seconds)}
        </div>
        <div className="mt-1 border-t border-border-subtle pt-1 text-micro text-text-muted">
          ruptures ({reality.total_opens})
        </div>
        <div className="flex justify-between text-micro text-text-muted">
          <span>small &lt;5m</span>
          <b className="text-text-primary">
            {reality.small_count} {formatMinutes(reality.small_seconds)}
          </b>
        </div>
        <div className="flex justify-between text-micro text-text-muted">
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
  onComplete,
  onResolve,
  openEditor = false,
  onFinishedEditorClosed,
  now = new Date(),
  lane = 0,
  laneCount = 1,
}: Props) {
  const { startsAt, endsAt: persistedEndsAt } = getBlockTimes(block, type);
  const blockId = getBlockId(block, type);
  const title = getBlockTitle(block, type);
  const isTask = type === "task";
  const blockTypeLabel = isPlannerBlock(type)
    ? formatBlockType(block as TimeBlockOut)
    : null;
  const plannerBlock = isPlannerBlock(type) ? (block as TimeBlockOut) : null;
  const lifeArea =
    plannerBlock?.life_area ?? (isPlannerBlock(type) ? "personal" : undefined);
  const status = plannerBlock?.status ?? "planned";
  const isRunning = plannerBlock ? isRunningSlot(plannerBlock) : false;
  const isDone = status === "done";
  const isMissed = status === "missed";
  const endsAt = plannerBlock
    ? blockEnd(plannerBlock, now)
    : (persistedEndsAt ?? startsAt);
  const recurrence = plannerBlock?.recurrence ?? null;
  const canComplete =
    isTask &&
    plannerBlock != null &&
    canCompleteSlot(plannerBlock) &&
    Boolean(onComplete);
  const isResolved = plannerBlock ? isResolvedSlot(plannerBlock) : false;
  const canDragBlock = isTask && plannerBlock != null && canDrag(plannerBlock);
  const canEditBlock = isTask && plannerBlock != null && canEdit(plannerBlock);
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
      disabled: !canDragBlock,
    });

  const dragStyle = transform
    ? { transform: CSS.Translate.toString(transform) }
    : undefined;

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const handleDelete = useCallback(
    (id: string = blockId, scope?: RecurrenceScope) => {
      if (isRunning) return;
      if (!onDelete) return;

      // A recurring occurrence may still be cancelled by the scope dialog, so
      // leave it visible and let the page ask which slots to remove.
      if (scope || plannerBlock?.series_id) {
        onDelete(id, scope);
        return;
      }

      if (prefersReducedMotion) {
        // Skip animation, delete immediately
        onDelete(id, scope);
        return;
      }

      // Play fly-back animation then delete
      setIsFlyingBack(true);
      setTimeout(() => {
        onDelete(id, scope);
      }, 200);
    },
    [
      onDelete,
      blockId,
      prefersReducedMotion,
      isRunning,
      plannerBlock?.series_id,
    ],
  );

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
    if (!canEditBlock) return;
    pointerDownPos.current = { x: e.clientX, y: e.clientY };
    if (!canDragBlock) return;
    if (dragPointerDown) dragPointerDown(e);
  };

  const handleClick = (e: React.MouseEvent) => {
    if (!canEditBlock) return;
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
    if (autoOpenedRef.current || !canEditBlock || !blockRef.current) return;
    const rect = blockRef.current.getBoundingClientRect();
    setEditorRect({
      top: rect.top,
      bottom: rect.bottom,
      left: rect.left,
      width: rect.width,
    });
    setShowEditor(true);
    autoOpenedRef.current = true;
  }, [canEditBlock, openEditor]);

  return (
    <div
      ref={(node) => {
        if (isTask) setNodeRef(node);
        (blockRef as React.MutableRefObject<HTMLDivElement | null>).current =
          node;
      }}
      {...(canDragBlock ? attributes : {})}
      className={`absolute rounded-md overflow-hidden ${
        isTask
          ? `border group ${
              isDone
                ? "border-accent-gold-soft bg-accent-gold-pale/60"
                : isMissed
                  ? "border-dashed border-border-default bg-transparent"
                  : `border-accent-gold-pale bg-bg-card ${
                      !canDragBlock
                        ? "cursor-default"
                        : isDragging
                          ? "cursor-grabbing"
                          : "cursor-grab"
                    }`
            }`
          : "bg-bg-page border border-border-default cursor-default"
      } ${isDragging ? "opacity-50" : ""} ${isFlyingBack ? "animate-flyback" : ""}`}
      style={{
        top: topPx,
        height: heightPx,
        ...laneInsets(lane, laneCount),
        borderLeftWidth: 3,
        borderLeftColor: isTask ? lifeAreaBorderColor(lifeArea) : "#bdbdbd",
        transition: prefersReducedMotion ? "none" : "all 120ms ease-out",
        zIndex: isDragging ? 50 : 10,
        ...dragStyle,
      }}
      role="gridcell"
      aria-label={`${title}, ${formatTimeRange(startsAt, endsAt)}`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onPointerDown={canEditBlock ? handlePointerDown : undefined}
      onClick={canEditBlock ? handleClick : undefined}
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
            className={`relative z-10 min-w-0 flex-1 truncate text-label leading-tight ${titleClassName}`}
          >
            {title}
          </span>
          {isTask && (canComplete || isDone || isMissed) && (
            <button
              type="button"
              aria-label={
                isDone ? "Done" : isMissed ? "Missed" : "Mark as complete"
              }
              disabled={!canComplete}
              onPointerDown={(event) => event.stopPropagation()}
              onClick={(event) => {
                event.stopPropagation();
                if (canComplete) onComplete?.(blockId);
              }}
              className={`relative z-10 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-micro ${
                isDone
                  ? "border-accent-gold bg-accent-gold text-white"
                  : isMissed
                    ? "border-border-default bg-transparent text-text-dim"
                    : "border-border-default bg-bg-card text-transparent hover:border-accent-gold"
              }`}
            >
              {isDone ? "✓" : isMissed ? "" : "✓"}
            </button>
          )}
        </div>
        <div
          className={`relative z-10 mt-0.5 flex min-w-0 items-center gap-1.5 ${
            isResolved ? "opacity-80" : ""
          }`}
        >
          {blockTypeLabel && (
            <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-micro font-medium uppercase tracking-wide text-text-muted">
              {blockTypeLabel}
            </span>
          )}
          {recurrence && (
            <Chip
              variant="gold"
              size="sm"
              micro
              className="shrink-0"
              data-testid="repeat-chip"
            >
              ↻ {cadenceLabel(recurrence)}
            </Chip>
          )}
          {lifeArea && <LifeAreaChip lifeArea={lifeArea} />}
        </div>
        {/* Goal pill — task blocks only */}
        {isTask && plannerBlock?.goal && heightPx >= 60 && (
          <div className="relative z-10 mt-0.5 flex min-w-0 items-center">
            <span className="inline-flex max-w-full items-center truncate rounded-full bg-accent-gold/15 px-1.5 py-0.5 text-micro font-medium text-accent-gold-dark">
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
                  className="inline-flex max-w-[100px] items-center truncate rounded bg-bg-chip px-1 py-0.5 text-micro text-text-primary"
                >
                  {task.title}
                </span>
              ))}
              {plannerBlock.tasks.length > 2 && (
                <span className="text-micro text-text-dim">
                  +{plannerBlock.tasks.length - 2}
                </span>
              )}
            </div>
          )}
        <span className="relative z-10 mt-0.5 text-tiny text-text-dim">
          {isRunning
            ? formatElapsed(startsAt, now)
            : formatTimeRange(startsAt, endsAt)}
        </span>

        {/* Delete icon — visible on hover, task blocks only */}
        {isTask && !isRunning && isHovered && !isFlyingBack && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              handleDelete();
            }}
            className="absolute bottom-1 right-1 w-4 h-4 flex items-center justify-center rounded text-text-dim hover:text-accent-red transition-colors"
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

      {/* Resize handles — a resize re-times the slot, so it follows canDrag */}
      {canDragBlock && (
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
        canEditBlock &&
        showEditor &&
        editorRect &&
        createPortal(
          <SlotEditor
            block={block as TimeBlockOut}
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
            onResolve={
              onResolve
                ? (target) => {
                    setShowEditor(false);
                    onResolve(target);
                  }
                : undefined
            }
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
