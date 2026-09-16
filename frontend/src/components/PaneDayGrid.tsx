import { useDraggable, type DragEndEvent } from "@dnd-kit/core";
import { useEffect, useRef, useState } from "react";
import { cadenceLabel } from "../lib/recurrence";
import { addMinutesToTime, durationMinutes } from "../lib/plannerSlots";
import { formatLocalDate } from "../lib/dates";
import { MIN_TIME_BLOCK_HEIGHT_PX, timeToPixel } from "../lib/timeGrid";
import { Chip, LifeAreaChip } from "../ui";
import type { TimeBlockOut } from "../types/planner";
import { ResizeHandle } from "./ResizeHandle";
import { WorkspaceDnd } from "./WorkspaceDnd";

const ROW_HEIGHT = 48;
const HALF_ROW = ROW_HEIGHT / 2; // 15-minute snap
const SNAP_MINUTES = 15;
const GUTTER = 52;
const TOTAL_HEIGHT = ROW_HEIGHT * 48;

interface PaneDayGridProps {
  date: string;
  blocks: TimeBlockOut[];
  /** Ticking clock, reused for the now line, running block, and focus pill. */
  now: Date;
  /** A dragged block's new span, already snapped and ISO-encoded. */
  onMove: (
    blockId: string,
    next: { starts_at: string; ends_at: string },
  ) => void;
  /** A resized block edge. Only the touched edge is present. */
  onResize: (
    blockId: string,
    next: { starts_at?: string; ends_at?: string },
  ) => void;
  onComplete: (blockId: string) => void;
  onUncomplete: (blockId: string) => void;
  onOpen: (
    block: TimeBlockOut,
    anchor: { x: number; y: number },
  ) => void;
  scrollToNow: boolean;
}

function timePart(value: string): string {
  return value.includes("T") ? value.slice(11, 16) : value.slice(0, 5);
}

function formatTimeRange(startsAt: string, endsAt: string): string {
  return `${timePart(startsAt)} – ${timePart(endsAt)}`;
}

function formatElapsed(startsAt: string, now: Date): string {
  const seconds = Math.max(
    0,
    Math.floor((now.getTime() - new Date(startsAt).getTime()) / 1000),
  );
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function hourLabel(hour: number): string {
  if (hour === 0) return "12 AM";
  if (hour === 12) return "12 PM";
  return hour < 12 ? `${hour} AM` : `${hour - 12} PM`;
}

function getNowPixel(now: Date): number {
  return now.getHours() * 96 + (now.getMinutes() / 30) * ROW_HEIGHT;
}

function lifeAreaBorder(lifeArea?: string): string {
  if (lifeArea === "work") return "var(--color-accent-gold)";
  if (lifeArea === "personal") return "var(--color-life-personal-text)";
  return "var(--color-border-default)";
}

/**
 * Shift a block's wall-clock span by whole 15-minute snaps. Uses the day the
 * Pane is showing (not the block's stored date) so a timezone-normalised
 * `starts_at` still moves within the visible grid, matching the Planner.
 */
function moveBlockByDelta(
  block: TimeBlockOut,
  date: string,
  deltaY: number,
): { starts_at: string; ends_at: string } | null {
  if (block.status === "in_progress" || block.status === "cancelled") return null;
  if (!block.ends_at) return null;
  const snaps = Math.round(deltaY / HALF_ROW);
  if (snaps === 0) return null;
  const start = timePart(block.starts_at);
  const duration = durationMinutes(start, timePart(block.ends_at)) || 30;
  const newStart = addMinutesToTime(start, snaps * SNAP_MINUTES);
  const newEnd = addMinutesToTime(newStart, duration);
  return {
    starts_at: `${date}T${newStart}:00`,
    ends_at: `${date}T${newEnd}:00`,
  };
}

function PaneGridBlock({
  block,
  now,
  onResize,
  onComplete,
  onUncomplete,
  onOpen,
}: {
  block: TimeBlockOut;
  now: Date;
  onResize: PaneDayGridProps["onResize"];
  onComplete: (blockId: string) => void;
  onUncomplete: (blockId: string) => void;
  onOpen: PaneDayGridProps["onOpen"];
}) {
  const isRunning = block.status === "in_progress";
  const isDone = block.status === "done";
  const isMissed = block.status === "missed";
  const isCancelled = block.status === "cancelled";
  const endsAt = isRunning
    ? now.toISOString()
    : block.ends_at ?? block.starts_at;
  const topPx = timeToPixel(block.starts_at);
  const heightPx = Math.max(
    timeToPixel(endsAt) - topPx,
    MIN_TIME_BLOCK_HEIGHT_PX,
  );
  const recurrence = block.recurrence ?? null;

  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: `pane-block-${block.id}`,
      data: { zone: "pane-block", block },
      disabled: isRunning || isCancelled,
    });

  const pointerDown = useRef<{ x: number; y: number } | null>(null);
  const dragPointerDown = listeners?.onPointerDown;

  const handlePointerDown = (event: React.PointerEvent) => {
    if (isRunning || isCancelled) return;
    pointerDown.current = { x: event.clientX, y: event.clientY };
    dragPointerDown?.(event);
  };

  const handleClick = (event: React.MouseEvent) => {
    if (isDragging) return;
    if (pointerDown.current) {
      const dx = event.clientX - pointerDown.current.x;
      const dy = event.clientY - pointerDown.current.y;
      if (Math.sqrt(dx * dx + dy * dy) > 6) return;
    }
    onOpen(block, { x: event.clientX, y: event.clientY });
  };

  const statusClasses = isDone
    ? "border-accent-gold-soft bg-accent-gold-pale/60"
    : isMissed
      ? "border-dashed border-border-default bg-transparent"
      : isCancelled
        ? "border-border-subtle bg-transparent opacity-60"
        : isRunning
          ? "border-accent-gold bg-bg-card shadow-sm"
          : "border-accent-gold-pale bg-bg-card";

  const titleClasses = isMissed
    ? "text-text-dim"
    : isCancelled
      ? "text-text-disabled"
      : isDone
        ? "text-text-secondary"
        : "font-medium text-text-primary";

  const dragTransform =
    isDragging && transform ? `translateY(${transform.y}px)` : undefined;

  const showMeta = heightPx >= 40;

  return (
    <div
      ref={setNodeRef}
      {...attributes}
      role="gridcell"
      aria-label={`${block.title}, ${formatTimeRange(block.starts_at, endsAt)}`}
      data-testid="pane-block"
      data-status={block.status}
      className={`group absolute overflow-hidden rounded-md border ${statusClasses} ${
        isDragging ? "z-50 opacity-80" : "z-10"
      } ${isRunning || isCancelled ? "cursor-default" : "cursor-grab"}`}
      style={{
        top: topPx,
        height: heightPx,
        left: GUTTER,
        right: 8,
        borderLeftWidth: 3,
        borderLeftStyle: "solid",
        borderLeftColor: lifeAreaBorder(block.life_area),
        transform: dragTransform,
        transition: "transform 120ms ease-out, background-color 120ms ease-out",
      }}
      onPointerDown={handlePointerDown}
      onClick={handleClick}
    >
      <div className="flex h-full flex-col justify-center gap-0.5 px-2 py-1">
        <div className="flex min-w-0 items-start gap-1.5">
          <span
            className={`min-w-0 flex-1 truncate text-label leading-tight ${titleClasses}`}
          >
            {block.title}
          </span>
          {!isRunning && !isCancelled && (
            <CompleteCircle
              isDone={isDone}
              isMissed={isMissed}
              onComplete={() => onComplete(block.id)}
              onUncomplete={() => onUncomplete(block.id)}
            />
          )}
        </div>

        {showMeta && (
          <div className="flex min-w-0 flex-wrap items-center gap-1">
            {recurrence && (
              <Chip
                variant="gold"
                size="sm"
                micro
                data-testid="repeat-chip"
              >
                ↻ {cadenceLabel(recurrence)}
              </Chip>
            )}
            {block.life_area && <LifeAreaChip lifeArea={block.life_area} />}
            <span
              className={`shrink-0 text-tiny ${
                isRunning ? "font-mono text-accent-gold-dark" : "text-text-dim"
              }`}
            >
              {isRunning
                ? formatElapsed(block.starts_at, now)
                : formatTimeRange(block.starts_at, endsAt)}
            </span>
          </div>
        )}
      </div>

      {!isRunning && !isCancelled && (
        <>
          <ResizeHandle
            blockId={block.id}
            startsAt={block.starts_at}
            endsAt={endsAt}
            edge="top"
            onResize={onResize}
          />
          <ResizeHandle
            blockId={block.id}
            startsAt={block.starts_at}
            endsAt={endsAt}
            edge="bottom"
            onResize={onResize}
          />
        </>
      )}
    </div>
  );
}

function CompleteCircle({
  isDone,
  isMissed,
  onComplete,
  onUncomplete,
}: {
  isDone: boolean;
  isMissed: boolean;
  onComplete: () => void;
  onUncomplete: () => void;
}) {
  if (isMissed) {
    return (
      <span
        aria-label="Missed"
        className="h-4 w-4 shrink-0 rounded-full border border-border-default bg-transparent"
      />
    );
  }
  return (
    <button
      type="button"
      aria-label={isDone ? "Mark as not done" : "Mark as complete"}
      title={isDone ? "Mark as not done" : "Mark as complete"}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => {
        event.stopPropagation();
        if (isDone) {
          onUncomplete();
        } else {
          onComplete();
        }
      }}
      className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-micro ${
        isDone
          ? "border-accent-gold bg-accent-gold text-text-oncard-dark hover:border-accent-gold-dark hover:bg-accent-gold-soft"
          : "border-border-default bg-bg-card text-transparent hover:border-accent-gold"
      }`}
    >
      ✓
    </button>
  );
}

/**
 * The grid-only day surface the `planner.dayCalendar` Pane renders: an hours
 * gutter, a now line, and the day's blocks. No rails and no workspace chrome.
 * It owns a local `DndContext` so blocks move and resize inside the Pane.
 */
export function PaneDayGrid({
  date,
  blocks,
  now,
  onMove,
  onResize,
  onComplete,
  onUncomplete,
  onOpen,
  scrollToNow,
}: PaneDayGridProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [returnSignal, setReturnSignal] = useState(0);
  const isToday = date === formatLocalDate(now);

  useEffect(() => {
    const refresh = () => setReturnSignal((signal) => signal + 1);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  useEffect(() => {
    if (!isToday || !scrollToNow || !scrollRef.current) return;
    const offset = Math.max(0, getNowPixel(new Date()) - 80);
    scrollRef.current.scrollTo({ top: offset, behavior: "smooth" });
  }, [isToday, date, scrollToNow, returnSignal]);

  const handleDragEnd = (event: DragEndEvent) => {
    const data = event.active.data.current;
    if (!data || data.zone !== "pane-block") return;
    const block = data.block as TimeBlockOut | undefined;
    if (!block) return;
    const next = moveBlockByDelta(block, date, event.delta.y);
    if (next) onMove(block.id, next);
  };

  return (
    <div
      ref={scrollRef}
      className="max-h-[70vh] overflow-y-auto"
      data-testid="pane-day-grid"
    >
      <WorkspaceDnd onDragEnd={handleDragEnd} renderOverlay={() => null}>
        <div
          className="relative"
          style={{ height: TOTAL_HEIGHT }}
          role="grid"
          aria-label="Day calendar"
        >
          {Array.from({ length: 24 }, (_, hour) => (
            <div
              key={hour}
              className="absolute inset-x-0"
              style={{ top: hour * 96, height: 96 }}
            >
              <div
                className="absolute text-tiny text-text-dim"
                style={{
                  width: GUTTER - 8,
                  top: -6,
                  textAlign: "right",
                }}
                aria-hidden="true"
              >
                {hourLabel(hour)}
              </div>
              <div
                className="absolute border-t border-border-default"
                style={{ left: GUTTER, right: 0, top: 0 }}
              />
              <div
                className="absolute border-t border-dashed border-border-subtle"
                style={{ left: GUTTER, right: 0, top: ROW_HEIGHT }}
              />
            </div>
          ))}

          {isToday && (
            <div
              className="pointer-events-none absolute z-20"
              style={{ top: getNowPixel(now), left: 0, right: 0 }}
              aria-hidden="true"
            >
              <div
                className="absolute rounded-full bg-accent-red"
                style={{ width: 8, height: 8, left: 2, top: -4 }}
              />
              <div
                className="absolute bg-accent-red"
                style={{ left: GUTTER - 4, right: 0, height: 2, top: 0 }}
              />
            </div>
          )}

          {blocks.map((block) => (
            <PaneGridBlock
              key={block.id}
              block={block}
              now={now}
              onResize={onResize}
              onComplete={onComplete}
              onUncomplete={onUncomplete}
              onOpen={onOpen}
            />
          ))}
        </div>
      </WorkspaceDnd>
    </div>
  );
}
