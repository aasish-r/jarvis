import { useEffect, useMemo, useRef, useState } from "react";
import type { GoalResponse } from "../types/goals";
import type {
  GCalEvent,
  PlannerDigitalWellbeing,
  SuggestedBlock,
  RecurrenceScope,
  SlotCreateRequest,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";
import { assignLanes, type LaneSpan } from "../lib/blockLanes";
import { formatLocalDate } from "../lib/dates";
import { addMinutesToTime, compareTimes } from "../lib/plannerSlots";
import { nowToPixel, timeToPixel } from "../lib/timeGrid";
import { GridBlock } from "./GridBlock";
import { ManualSlotPopover } from "./ManualSlotPopover";
import { PlannerDistractionOverlay } from "./PlannerDistractionOverlay";
import { ProposedBlock } from "./ProposedBlock";
import { TimeSlot } from "./TimeSlot";
import { useOpenTasks } from "../hooks/useOpenTasks";

interface Props {
  scheduledBlocks: TimeBlockOut[];
  gcalEvents: GCalEvent[];
  digitalWellbeing?: PlannerDigitalWellbeing;
  selectedDate: string;
  onCreateSlot?: (data: SlotCreateRequest) => void;
  onDeleteBlock?: (id: string, scope?: RecurrenceScope) => void;
  onResizeBlock?: (id: string, newEndsAt: string) => void;
  onUpdateBlock?: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onCompleteBlock?: (id: string) => void;
  onResolveBlock?: (block: TimeBlockOut) => void;
  finishedBlockId?: string | null;
  onFinishedEditorClosed?: () => void;
  onFinishedSlotUpdate?: (id: string, data: SlotUpdateRequest) => Promise<void>;
  suggestedBlocks?: SuggestedBlock[];
  blockStatuses?: Record<number, "pending" | "accepted" | "rejected">;
  onAcceptBlock?: (index: number) => void;
  onRejectBlock?: (index: number) => void;
  /** Indices whose suggested-block slot write is in flight (single-flight). */
  acceptingBlockIndices?: number[];
  onHoverSuggestedBlock?: (index: number | null) => void;
  highlightedBlockIndex?: number | null;
  visibleSuggestedBlockIndices?: number[];
  taskMap?: Record<string, string>;
  goals?: GoalResponse[];
}

/** The React key (and lane id) for a calendar event without a stable id. */
function gcalBlockId(event: GCalEvent, index: number): string {
  return (event.id as string | undefined) || `gcal-${event.start}-${index}`;
}

interface DraftSelection {
  startTime: string;
  endTime: string;
}

export function TimeGrid({
  scheduledBlocks,
  gcalEvents,
  digitalWellbeing,
  selectedDate,
  onCreateSlot,
  onDeleteBlock,
  onResizeBlock,
  onUpdateBlock,
  onCompleteBlock,
  onResolveBlock,
  finishedBlockId,
  onFinishedEditorClosed,
  onFinishedSlotUpdate,
  suggestedBlocks,
  blockStatuses,
  onAcceptBlock,
  onRejectBlock,
  acceptingBlockIndices,
  onHoverSuggestedBlock,
  highlightedBlockIndex,
  visibleSuggestedBlockIndices,
  taskMap,
  goals,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState(() => new Date());
  const [returnSignal, setReturnSignal] = useState(0);
  const selectionStartRef = useRef<string | null>(null);
  const selectionMovedRef = useRef(false);
  const draftRef = useRef<DraftSelection | null>(null);
  const [draftSelection, setDraftSelection] = useState<DraftSelection | null>(
    null,
  );
  const [activeCreateDraft, setActiveCreateDraft] =
    useState<DraftSelection | null>(null);
  const { tasks: openTasks } = useOpenTasks();
  const otherLinkedIds = useMemo(() => {
    const ids = new Set<string>();
    scheduledBlocks.forEach((block) => {
      block.tasks.forEach((task) => ids.add(task.id));
    });
    return ids;
  }, [scheduledBlocks]);
  const lanePlacements = useMemo(() => {
    const spans: LaneSpan[] = [];
    for (const block of scheduledBlocks) {
      const start = Date.parse(block.starts_at);
      if (!Number.isFinite(start)) continue;
      const end = block.ends_at ? Date.parse(block.ends_at) : start;
      spans.push({
        id: block.id,
        start,
        end: Number.isFinite(end) ? end : start,
      });
    }
    gcalEvents.forEach((event, index) => {
      // All-day events carry no clock window to divide up.
      if (event.all_day === true) return;
      const start = Date.parse(String(event.start ?? ""));
      const end = Date.parse(String(event.end ?? ""));
      if (!Number.isFinite(start) || !Number.isFinite(end)) return;
      spans.push({
        id: gcalBlockId(event, index),
        start,
        end,
      });
    });
    return assignLanes(spans);
  }, [scheduledBlocks, gcalEvents]);
  const slots = useMemo(() => {
    const result: { time: string; isHour: boolean }[] = [];
    for (let h = 0; h < 24; h++) {
      for (let m = 0; m < 60; m += 30) {
        const time = `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
        result.push({ time, isHour: m === 0 });
      }
    }
    return result;
  }, []);
  const isToday = selectedDate === formatLocalDate(now);
  const visibleSuggestedBlockIndexSet = useMemo(
    () =>
      visibleSuggestedBlockIndices
        ? new Set(visibleSuggestedBlockIndices)
        : null,
    [visibleSuggestedBlockIndices],
  );

  const updateDraftSelection = (startTime: string, currentTime: string) => {
    const startComesFirst = compareTimes(startTime, currentTime) <= 0;
    const nextDraft = {
      startTime: startComesFirst ? startTime : currentTime,
      endTime: addMinutesToTime(startComesFirst ? currentTime : startTime, 30),
    };
    draftRef.current = nextDraft;
    setDraftSelection(nextDraft);
  };

  const handleSelectionStart = (time: string) => {
    if (!onCreateSlot) return;
    setActiveCreateDraft(null);
    selectionStartRef.current = time;
    selectionMovedRef.current = false;
    draftRef.current = null;
    setDraftSelection(null);
  };

  const handleSelectionMove = (time: string) => {
    if (!selectionStartRef.current) return;
    selectionMovedRef.current = true;
    updateDraftSelection(selectionStartRef.current, time);
  };

  const handleSelectionEnter = (time: string) => {
    if (!selectionStartRef.current) return;
    if (time !== selectionStartRef.current) {
      selectionMovedRef.current = true;
    }
    updateDraftSelection(selectionStartRef.current, time);
  };

  const handleSelectionEnd = () => {
    if (!selectionStartRef.current) return;
    if (selectionMovedRef.current && draftRef.current) {
      setActiveCreateDraft(draftRef.current);
    }
    selectionStartRef.current = null;
    selectionMovedRef.current = false;
    draftRef.current = null;
    setDraftSelection(null);
  };

  const isTimeSelected = (time: string): boolean => {
    if (!draftSelection) return false;
    return (
      compareTimes(time, draftSelection.startTime) >= 0 &&
      compareTimes(time, draftSelection.endTime) < 0
    );
  };

  useEffect(() => {
    const refreshNow = () => setNow(new Date());
    const handleReturn = () => {
      refreshNow();
      setReturnSignal((signal) => signal + 1);
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") handleReturn();
    };

    const interval = window.setInterval(refreshNow, 1_000);
    window.addEventListener("focus", handleReturn);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", handleReturn);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, []);

  // Auto-scroll to now-line minus 80px on initial load, date change, and return.
  useEffect(() => {
    if (!isToday || !scrollRef.current) return;
    const offset = Math.max(0, nowToPixel(new Date()) - 80);
    const prefersReducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    scrollRef.current.scrollTo({
      top: offset,
      behavior: prefersReducedMotion ? "instant" : "smooth",
    });
  }, [isToday, selectedDate, returnSignal]);

  return (
    <div
      ref={scrollRef}
      className="flex-1 overflow-y-auto relative"
      role="grid"
      aria-label="Daily time grid"
    >
      <div className="relative" style={{ height: 48 * 48 }}>
        {/* Hour labels + time slot rows */}
        {slots.map(({ time, isHour }) => (
          <div
            key={time}
            className="absolute w-full"
            style={{ top: timeToPixel(time), height: 48 }}
            role="row"
          >
            {/* Hour label in left gutter */}
            {isHour && (
              <div
                className="absolute left-0 text-label text-text-dim font-normal leading-none select-none"
                style={{
                  width: 52,
                  top: -6,
                  textAlign: "right",
                  paddingRight: 8,
                }}
                aria-hidden="true"
              >
                {time}
              </div>
            )}

            {/* Slot area (offset by gutter) */}
            <div className="absolute" style={{ left: 52, right: 0 }}>
              <TimeSlot
                time={time}
                isHour={isHour}
                onSelectionStart={
                  onCreateSlot ? handleSelectionStart : undefined
                }
                onSelectionMove={onCreateSlot ? handleSelectionMove : undefined}
                onSelectionEnter={
                  onCreateSlot ? handleSelectionEnter : undefined
                }
                onSelectionEnd={onCreateSlot ? handleSelectionEnd : undefined}
                isSelecting={isTimeSelected(time)}
              >
                {activeCreateDraft?.startTime === time && onCreateSlot && (
                  <ManualSlotPopover
                    selectedDate={selectedDate}
                    startTime={time}
                    endTime={activeCreateDraft.endTime}
                    tasks={openTasks}
                    goals={goals ?? []}
                    otherLinkedIds={otherLinkedIds}
                    onCreate={onCreateSlot}
                    onClose={() => setActiveCreateDraft(null)}
                  />
                )}
              </TimeSlot>
            </div>
          </div>
        ))}

        {/* Now-line (today only) */}
        {isToday && <NowLine now={now} />}

        {/* Day-wide distraction overlay bands */}
        {digitalWellbeing && (
          <PlannerDistractionOverlay segments={digitalWellbeing.segments} />
        )}

        {/* Scheduled task blocks */}
        {scheduledBlocks.map((block) => (
          <GridBlock
            key={block.id}
            block={block}
            type="task"
            lane={lanePlacements.get(block.id)?.lane ?? 0}
            laneCount={lanePlacements.get(block.id)?.laneCount ?? 1}
            tasks={openTasks}
            goals={goals ?? []}
            otherLinkedIds={otherLinkedIds}
            onDelete={onDeleteBlock}
            onResize={onResizeBlock}
            onUpdate={
              finishedBlockId === block.id && onFinishedSlotUpdate
                ? onFinishedSlotUpdate
                : onUpdateBlock
            }
            onComplete={onCompleteBlock}
            onResolve={onResolveBlock}
            openEditor={finishedBlockId === block.id}
            onFinishedEditorClosed={onFinishedEditorClosed}
            now={now}
          />
        ))}

        {/* GCal event blocks */}
        {gcalEvents.map((event, index) => {
          const gcalId = gcalBlockId(event, index);
          const placement = lanePlacements.get(gcalId);
          return (
            <GridBlock
              key={gcalId}
              block={event}
              type="gcal"
              lane={placement?.lane ?? 0}
              laneCount={placement?.laneCount ?? 1}
              tasks={openTasks}
              otherLinkedIds={otherLinkedIds}
            />
          );
        })}

        {/* Suggested ghost blocks from the board handoff */}
        {suggestedBlocks?.map((block, index) => {
          if (
            visibleSuggestedBlockIndexSet &&
            !visibleSuggestedBlockIndexSet.has(index)
          ) {
            return null;
          }
          const status = blockStatuses?.[index] ?? "pending";
          const suggestedWriteInFlight =
            (acceptingBlockIndices?.length ?? 0) > 0;
          // Rejected blocks handle their own fade-out, then unmount.
          // Accepted blocks unmount once the real scheduled slot exists —
          // otherwise the persisted overlay shadows the real GridBlock and
          // makes deletion appear to fail.
          if (status === "rejected" || status === "accepted") return null;
          return (
            <ProposedBlock
              key={`suggested-${index}`}
              block={block}
              index={index}
              status={status}
              onAccept={onAcceptBlock ?? (() => {})}
              onReject={onRejectBlock ?? (() => {})}
              isAccepting={acceptingBlockIndices?.includes(index) ?? false}
              acceptDisabled={suggestedWriteInFlight}
              onHover={onHoverSuggestedBlock}
              isHighlighted={highlightedBlockIndex === index}
              taskMap={taskMap}
            />
          );
        })}
      </div>
    </div>
  );
}

function NowLine({ now }: { now: Date }) {
  const top = nowToPixel(now);

  return (
    <div
      className="absolute pointer-events-none z-20"
      style={{ top, left: 0, right: 0 }}
      aria-hidden="true"
    >
      {/* Red dot at left edge */}
      <div
        className="absolute rounded-full bg-accent-red"
        style={{ width: 10, height: 10, left: 4, top: -4 }}
      />
      {/* Red line */}
      <div
        className="absolute bg-accent-red"
        style={{ left: 16, right: 0, height: 2, top: 0 }}
      />
    </div>
  );
}
