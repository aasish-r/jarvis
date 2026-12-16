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
  isResolved as isResolvedSlot,
  isRunning as isRunningSlot,
  isUnanswered,
} from "../lib/slotStatus";
import { laneInsets } from "../lib/blockLanes";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import { Chip, IconButton } from "../ui";
import { CancelBlockPopover } from "./CancelBlockPopover";
import { LifeAreaChip } from "./LifeAreaChip";
import type { GoalResponse } from "../types/goals";
import type {
  GCalEvent,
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
  onResize?: (id: string, newEndsAt: string) => void;
  onUpdate?: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onComplete?: (id: string) => void;
  openEditor?: boolean;
  onFinishedEditorClosed?: () => void;
  now?: Date;
  /** Column this block occupies when another block shares its window. */
  lane?: number;
  /** Columns in this block's overlap group; 1 means full width. */
  laneCount?: number;
  /**
   * A block to flash and scroll into view (the `?action=resolve` deep link).
   * The grid compares it against its own block id.
   */
  highlightBlockId?: string | null;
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
              backgroundColor: "rgba(224,108,60,0.28)",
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
        <div className="text-xs text-text-muted">Time lost</div>
        <div className="text-base leading-none font-bold text-accent-umber">
          {formatMinutes(reality.total_lost_seconds)}
        </div>
        <div className="mt-1 border-t border-border-subtle pt-1 text-xs text-text-muted">
          ruptures ({reality.total_opens})
        </div>
        <div className="flex justify-between text-xs text-text-muted">
          <span>small &lt;5m</span>
          <b className="text-text-primary">
            {reality.small_count} {formatMinutes(reality.small_seconds)}
          </b>
        </div>
        <div className="flex justify-between text-xs text-text-muted">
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
  onResize,
  onUpdate,
  onComplete,
  openEditor = false,
  onFinishedEditorClosed,
  now = new Date(),
  lane = 0,
  laneCount = 1,
  highlightBlockId = null,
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
  // A planned block whose own end passed reads as unanswered, derived from the
  // clock — the status no longer has a stored missed value.
  const isUnansweredBlock =
    plannerBlock != null && isUnanswered(plannerBlock, now);
  const endsAt = plannerBlock
    ? blockEnd(plannerBlock, now)
    : (persistedEndsAt ?? startsAt);
  const recurrence = plannerBlock?.recurrence ?? null;
  const canComplete =
    plannerBlock != null &&
    canCompleteSlot(plannerBlock) &&
    Boolean(onComplete);
  const isResolved = plannerBlock ? isResolvedSlot(plannerBlock) : false;
  // `type === "task"` means "planner block" here (GCal is `"gcal"`), so every
  // planner block — focus or meeting — is click-to-editable: a running session
  // opens the content-only editor (task links only; Finish owns the clock).
  // Drag/resize stays planned-only.
  const isFocusBlock = plannerBlock?.block_type === "focus";
  const canDragBlock = plannerBlock != null && canDrag(plannerBlock);
  const canEditBlock = plannerBlock != null;
  // The X is the cancel anchor for the day-loop block kind (a focus block); it
  // never deletes directly, it opens the reason popover. The planner's cancel
  // route accepts a planned block only, so a done block has no X (and a running
  // or already-cancelled one does not either).
  const canCancelBlock =
    plannerBlock != null && isFocusBlock && plannerBlock.status === "planned";
  // The tick is the one completion gesture, for every block type in the
  // workspace — planned, and derived-unanswered once its end has passed.
  const showsCompletionCue =
    plannerBlock != null && (canComplete || isDone || isUnansweredBlock);
  const tickLabel = isDone
    ? "Done"
    : isUnansweredBlock
      ? "Mark missed as done"
      : "Mark as complete";
  const titleClassName = isUnansweredBlock
    ? "line-through text-text-dim"
    : isResolved
      ? "text-text-dim"
      : isTask
        ? "font-medium text-text-primary"
        : "font-normal text-text-muted";
  const isHighlighted =
    plannerBlock != null && highlightBlockId === plannerBlock.id;

  const topPx = timeToPixel(startsAt);
  const bottomPx = timeToPixel(endsAt);
  const heightPx = Math.max(bottomPx - topPx, MIN_TIME_BLOCK_HEIGHT_PX);

  const [showEditor, setShowEditor] = useState(false);
  const [editorRect, setEditorRect] = useState<{
    top: number;
    bottom: number;
    left: number;
    width: number;
  } | null>(null);
  const [cancelAnchor, setCancelAnchor] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const blockRef = useRef<HTMLDivElement>(null);
  const pointerDownPos = useRef<{ x: number; y: number } | null>(null);
  const autoOpenedRef = useRef(false);
  // The press that last dismissed the editor, and whether the gesture now in
  // flight began that way. A press on this block's own surface closes the
  // editor (capture phase) and must not have its click reopen it.
  const dismissingPressRef = useRef<PointerEvent | null>(null);
  const suppressClickRef = useRef(false);

  // The slot editor and the cancel popover are portaled into document.body but
  // stay inside this element's React tree, so their events bubble up to the
  // block's own handlers. Only a gesture on the block's surface may open the
  // editor or start a drag — otherwise closing the editor with its X (or
  // committing the popover) would immediately re-open the editor.
  const isOwnSurface = (target: EventTarget | null) =>
    target instanceof Node && Boolean(blockRef.current?.contains(target));

  // Only planned task blocks are draggable; a move is a silent plan edit.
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

  // The deep-link highlight scrolls its block into view once, without motion
  // when the user asked for reduced motion.
  useEffect(() => {
    if (!isHighlighted || !blockRef.current) return;
    blockRef.current.scrollIntoView?.({
      block: "center",
      behavior: prefersReducedMotion ? "auto" : "smooth",
    });
  }, [isHighlighted, prefersReducedMotion]);

  const getEditorAnchor = useCallback(() => {
    const rect = blockRef.current?.getBoundingClientRect();
    return rect
      ? {
          top: rect.top,
          bottom: rect.bottom,
          left: rect.left,
          width: rect.width,
        }
      : null;
  }, []);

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
    suppressClickRef.current =
      dismissingPressRef.current !== null &&
      dismissingPressRef.current === e.nativeEvent;
    if (!canEditBlock || !isOwnSurface(e.target)) return;
    pointerDownPos.current = { x: e.clientX, y: e.clientY };
    if (!canDragBlock) return;
    if (dragPointerDown) dragPointerDown(e);
  };

  const handleClick = (e: React.MouseEvent) => {
    if (!canEditBlock || !isOwnSurface(e.target)) return;
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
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

  function openCancel(event: React.MouseEvent<HTMLButtonElement>) {
    // The X belongs to the cancel gesture, not to the block's open-editor click
    // or its drag surface.
    event.stopPropagation();
    const rect = event.currentTarget.getBoundingClientRect();
    setCancelAnchor({ x: rect.left, y: rect.bottom + 4 });
  }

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
                : isUnansweredBlock
                  ? "border-dashed border-border-default bg-transparent"
                  : `border-accent-gold-pale bg-bg-card ${
                      isRunning
                        ? "cursor-pointer"
                        : !canDragBlock
                          ? "cursor-default"
                          : isDragging
                            ? "cursor-grabbing"
                            : "cursor-grab"
                    }`
            }`
          : "bg-bg-page border border-border-default cursor-default"
      } ${isDragging ? "opacity-50" : ""} ${
        isHighlighted
          ? `ring-2 ring-accent-umber ${prefersReducedMotion ? "" : "animate-pulse"}`
          : ""
      }`}
      style={{
        top: topPx,
        height: heightPx,
        ...laneInsets(lane, laneCount),
        borderLeftWidth: 3,
        borderLeftColor: isTask ? lifeAreaBorderColor(lifeArea) : "#bdbdbd",
        transition: prefersReducedMotion ? "none" : "all 120ms ease-out",
        zIndex: isDragging ? 50 : isHighlighted ? 30 : 10,
        ...dragStyle,
      }}
      role="gridcell"
      aria-label={`${title}, ${formatTimeRange(startsAt, endsAt)}`}
      data-highlighted={isHighlighted || undefined}
      onPointerDown={canEditBlock ? handlePointerDown : undefined}
      onClick={canEditBlock ? handleClick : undefined}
    >
      {/* Hover cue keyframes; the deep-link ring is a ui token class. */}
      <style>{`
        .group:hover {
          box-shadow: 0 4px 12px rgba(45, 42, 38, 0.08);
          transform: ${prefersReducedMotion ? "none" : "translateY(-1px)"};
        }
      `}</style>

      <div className="p-1.5 h-full flex flex-col justify-center relative overflow-hidden">
        {plannerBlock && !isRunning && plannerBlock.block_type === "focus" ? (
          <RealityOverlay block={plannerBlock} />
        ) : null}
        <div className="flex min-w-0 items-center gap-1.5">
          <span
            className={`relative z-10 min-w-0 flex-1 truncate text-body-sm leading-tight ${titleClassName}`}
          >
            {title}
          </span>
          {showsCompletionCue && (
            <button
              type="button"
              aria-label={tickLabel}
              title={tickLabel}
              disabled={!canComplete}
              onPointerDown={(event) => event.stopPropagation()}
              onClick={(event) => {
                event.stopPropagation();
                if (canComplete) onComplete?.(blockId);
              }}
              // 16px visible circle; the invisible ::after gives a 24px hit area
              // with a mouse and 44px on touch (look A: controls 44px, #580).
              className={`relative z-10 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-xs after:absolute after:-inset-1 after:content-[''] pointer-coarse:after:-inset-[14px] ${
                isDone
                  ? "border-accent-umber bg-accent-umber text-text-oncard-dark"
                  : isUnansweredBlock
                    ? "border-border-default bg-transparent text-text-dim"
                    : "border-border-default bg-bg-card text-transparent hover:border-accent-umber"
              }`}
            >
              ✓
            </button>
          )}
        </div>
        <div
          className={`relative z-10 mt-0.5 flex min-w-0 items-center gap-1.5 ${
            isResolved ? "opacity-80" : ""
          }`}
        >
          {blockTypeLabel && (
            <span className="shrink-0 rounded-full bg-bg-chip px-1.5 py-0.5 text-xs font-medium text-text-muted">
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
            <span className="inline-flex max-w-full items-center truncate rounded-full bg-accent-gold/15 px-1.5 py-0.5 text-xs font-medium text-accent-umber">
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
                  className="inline-flex max-w-[100px] items-center truncate rounded bg-bg-chip px-1 py-0.5 text-xs text-text-primary"
                >
                  {task.title}
                </span>
              ))}
              {plannerBlock.tasks.length > 2 && (
                <span className="text-xs text-text-dim">
                  +{plannerBlock.tasks.length - 2}
                </span>
              )}
            </div>
          )}
        <span className="relative z-10 mt-0.5 text-xs text-text-dim">
          {isRunning
            ? formatElapsed(startsAt, now)
            : formatTimeRange(startsAt, endsAt)}
        </span>

        {/* The block's cancel gesture: hover/focus reveals the X, which opens
            the reason popover instead of deleting anything itself. */}
        {canCancelBlock && (
          <IconButton
            label="Cancel block"
            onPointerDown={(event) => event.stopPropagation()}
            onClick={openCancel}
            className="absolute right-1 bottom-1 z-20 border border-border-subtle bg-bg-card opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100"
          >
            ×
          </IconButton>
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
            getAnchorRect={getEditorAnchor}
            onOutsidePress={(event) => {
              dismissingPressRef.current = event ?? null;
            }}
            onUpdate={(id, data) => {
              if (onUpdate) {
                return onUpdate(id, data);
              } else if (data.ends_at && onResize) {
                return onResize(id, data.ends_at);
              }
            }}
            onClose={() => {
              setShowEditor(false);
              if (openEditor) onFinishedEditorClosed?.();
            }}
          />,
          document.body,
        )}

      {/* The block X: same compact cancel popover the Pane and editor use. */}
      {plannerBlock && canCancelBlock && cancelAnchor && (
        <CancelBlockPopover
          block={plannerBlock}
          x={cancelAnchor.x}
          y={cancelAnchor.y}
          onDismiss={() => setCancelAnchor(null)}
          onCommitted={() => setCancelAnchor(null)}
        />
      )}
    </div>
  );
}
