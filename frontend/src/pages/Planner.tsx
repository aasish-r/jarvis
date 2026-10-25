import type { DragEndEvent } from "@dnd-kit/core";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { BulkApproveBar } from "../components/BulkApproveBar";
import { SessionFeedbackForm } from "../components/SessionFeedbackForm";
import { PlannerHeader } from "../components/PlannerHeader";
import { PlannerRail } from "../components/PlannerRail";
import { PlannerSetupCard } from "../components/PlannerSetupCard";
import { TaskRail } from "../components/TaskRail";
import { TimeGrid } from "../components/TimeGrid";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { useSuggestedPlan } from "../hooks/useSuggestedPlan";
import { useDayPlan } from "../hooks/useDayPlan";
import { usePlannerSlots } from "../hooks/usePlannerSlots";
import { usePlannerDragReschedule } from "../hooks/usePlannerDragReschedule";
import { usePlannerNotificationActions } from "../hooks/usePlannerNotificationActions";
import { useSlotCompletion } from "../hooks/useSlotCompletion";
import { useFocusSession } from "../hooks/useFocusSession";
import { useSettings } from "../hooks/useSettings";
import { useGoals } from "../hooks/useGoals";
import { useOpenTasks } from "../hooks/useOpenTasks";
import { todayLocalIso } from "../lib/dates";
import { localDate, timePart, timeRangeOf } from "../lib/plannerSlots";
import { buildTaskMap, resolveBlockTitle } from "../lib/resolveTaskTitle";
import { isRunning } from "../lib/slotStatus";
import type { LifeArea } from "../types/api";
import type { SuggestedBlock, TimeBlockOut } from "../types/planner";

/** How long the deep-link highlight stays on a block. */
const HIGHLIGHT_MS = 2400;

type LifeAreaFilter = "all" | LifeArea;

const LIFE_AREA_FILTERS: Array<{ value: LifeAreaFilter; label: string }> = [
  { value: "all", label: "All" },
  { value: "work", label: "Work" },
  { value: "personal", label: "Personal" },
];

function isValidIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

function matchesLifeAreaFilter(
  lifeArea: LifeArea | undefined,
  filter: LifeAreaFilter,
): boolean {
  return filter === "all" || (lifeArea ?? "personal") === filter;
}

/**
 * The drag overlay for the Planner workspace. Backlog tasks return `null` so
 * `WorkspaceDnd` falls back to its default task chip; scheduled blocks and
 * suggested ghost blocks render a small slot preview because a task chip would
 * be misleading.
 */
function renderPlannerOverlay(
  active: Record<string, unknown>,
  taskMap: Record<string, string>,
): ReactNode {
  if (active.type === "suggested") {
    const suggested = active.block as SuggestedBlock | undefined;
    if (!suggested) return null;
    return (
      <div className="rotate-2 shadow-floating">
        <div className="rounded-md border border-dashed border-accent-gold bg-bg-card px-3 py-2">
          <span className="text-label text-text-primary">
            {resolveBlockTitle(suggested, taskMap)}
          </span>
          <span className="ml-2 text-tiny text-text-dim">
            {suggested.starts_at} - {suggested.ends_at}
          </span>
        </div>
      </div>
    );
  }

  const block = active.block as TimeBlockOut | undefined;
  if (!block) return null;
  return (
    <div className="rotate-2 shadow-floating">
      <div className="rounded-md border border-accent-gold-pale bg-bg-card px-3 py-2">
        <span className="text-label text-text-primary">{block.title}</span>
      </div>
    </div>
  );
}

export function Planner() {
  const today = todayLocalIso();
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const rawDateParam = searchParams.get("date");
  const selectedDate =
    rawDateParam && isValidIsoDate(rawDateParam) ? rawDateParam : today;
  const [lifeAreaFilter, setLifeAreaFilter] = useState<LifeAreaFilter>("all");
  const [highlightBlockId, setHighlightBlockId] = useState<string | null>(null);
  const highlightTimerRef = useRef<number | null>(null);
  const suggestedFromBoard = useRef(false);

  const setSelectedDate = useCallback(
    (next: string) => {
      const nextParams = new URLSearchParams(searchParams);
      if (next === today) {
        nextParams.delete("date");
      } else {
        nextParams.set("date", next);
      }
      setSearchParams(nextParams, { replace: false });
    },
    [searchParams, setSearchParams, today],
  );

  const { dayPlan, loading, error, refetch } = useDayPlan(selectedDate);
  const { createSlot, updateSlot, updateSlotAsync, completeSlotAsync } =
    usePlannerSlots(selectedDate);
  const {
    startFocus,
    finishFocus,
    isStarting,
    isFinishing,
    startError,
    finishError,
  } = useFocusSession(selectedDate);
  const { settings, update: updateSettings } = useSettings();
  const { data: goals = [] } = useGoals();
  const { tasks: openTasks } = useOpenTasks();

  // Build id-to-title map for suggested block title resolution. Suggested
  // blocks reference the board's TODAY task ids, which the day plan's rail does
  // not carry (tasks scheduled for today sit outside `plannable_tasks`); the
  // open-task read shares the grid's cached query, so titles resolve without an
  // extra request. The suggestion hook needs this before it renders, because
  // accepting a ghost block writes this title onto the slot.
  const taskMap = useMemo(() => {
    const map = buildTaskMap(dayPlan?.unscheduled_tasks ?? []);
    for (const task of openTasks) map[task.id] = task.title;
    return map;
  }, [dayPlan?.unscheduled_tasks, openTasks]);

  // Deterministic board handoff suggestion (no AI planner, nothing placed
  // until the user accepts a ghost block).
  const {
    suggest,
    isSuggesting,
    suggestError,
    plan,
    blockStatuses,
    acceptingBlockIndices,
    isWriteInFlight,
    acceptError,
    clearAcceptError,
    acceptBlock,
    rejectBlock,
    approveAll,
    rejectAll,
    moveSuggestedBlock,
  } = useSuggestedPlan(selectedDate, taskMap);

  const handleDragEnd = usePlannerDragReschedule({
    selectedDate,
    createSlot,
    updateSlot,
  });

  /**
   * The workspace drag end routes a dragged suggested block to its local
   * suggestion state (no write); every other drag keeps its existing meaning
   * (backlog → new slot, scheduled block → reschedule).
   */
  const handleWorkspaceDragEnd = useCallback(
    (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (source?.type === "suggested") {
        if (
          target?.zone === "grid-slot" &&
          typeof target.startsAt === "string" &&
          typeof source.index === "number"
        ) {
          moveSuggestedBlock(source.index, target.startsAt);
        }
        return;
      }
      handleDragEnd(event);
    },
    [handleDragEnd, moveSuggestedBlock],
  );

  const {
    handleCompleteBlock,
    handleFinishFocus,
    handleFinishedSlotUpdate,
    finishedBlockId,
    focusCheckinBlockId,
    clearFinishedBlock,
    clearFocusCheckin,
  } = useSlotCompletion({
    completeSlotAsync,
    updateSlotAsync,
    finishFocus,
    refetch,
  });

  // The focus check-in names the block's attached tasks; the block is looked up
  // in the loaded day plan (the hook only hands back its id).
  const focusCheckinBlock = useMemo(
    () =>
      dayPlan?.scheduled_blocks.find(
        (block) => block.id === focusCheckinBlockId,
      ) ?? null,
    [dayPlan, focusCheckinBlockId],
  );

  const {
    notificationMessage,
    setNotificationMessage,
    notificationBlock,
    notificationAction,
    requestSnooze,
    requestCancel,
    clearAction,
  } = usePlannerNotificationActions({ dayPlan, refetch });

  // `?from=board` — the whiteboard handoff. It carries TODAY's task ids in
  // manual order through route state; once the day plan has loaded, ask for one
  // deterministic suggestion and show it as ghost blocks. Nothing is placed
  // until the user accepts a block.
  const fromBoard = searchParams.get("from") === "board";
  const handoffTaskIds =
    (location.state as { taskIds?: string[] } | null)?.taskIds ?? null;
  const handoffTaskCount = handoffTaskIds?.length ?? 0;

  useEffect(() => {
    if (
      !fromBoard ||
      suggestedFromBoard.current ||
      !dayPlan ||
      handoffTaskCount === 0
    )
      return;
    suggestedFromBoard.current = true;
    suggest(handoffTaskIds ?? undefined);
  }, [dayPlan, fromBoard, handoffTaskIds, handoffTaskCount, suggest]);

  // `?slot_id=<id>&action=resolve` — the end-of-slot check-in deep link (#209
  // emits it). It selects the block's day (the URL `date` or today), highlights
  // and scrolls to the block, then clears the query so a reload cannot replay
  // it. No sheet opens: the block's own tick and cancel controls are the
  // resolution.
  const handledResolveLink = useRef<string | null>(null);
  useEffect(() => {
    const action = searchParams.get("action");
    const slotId = searchParams.get("slot_id");
    if (action !== "resolve") {
      handledResolveLink.current = null;
      return;
    }
    if (!dayPlan) return;
    const key = `${selectedDate}:${slotId ?? ""}`;
    if (handledResolveLink.current === key) return;
    handledResolveLink.current = key;

    const next = new URLSearchParams(searchParams);
    next.delete("action");
    next.delete("slot_id");
    setSearchParams(next, { replace: true });

    const block = slotId
      ? (dayPlan.scheduled_blocks ?? []).find((item) => item.id === slotId)
      : undefined;
    if (!block || localDate(block.starts_at) !== selectedDate) {
      queueMicrotask(() =>
        setNotificationMessage("This slot is no longer available."),
      );
      return;
    }
    // The block's own controls are the resolution, so the link only highlights
    // where they are. The microtask keeps the effect from cascading a render.
    queueMicrotask(() => {
      setHighlightBlockId(block.id);
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
      highlightTimerRef.current = window.setTimeout(() => {
        setHighlightBlockId(null);
        highlightTimerRef.current = null;
      }, HIGHLIGHT_MS);
    });
  }, [
    dayPlan,
    searchParams,
    selectedDate,
    setNotificationMessage,
    setSearchParams,
  ]);

  useEffect(
    () => () => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    },
    [],
  );

  const filteredScheduledBlocks = useMemo(
    () =>
      (dayPlan?.scheduled_blocks ?? []).filter((block) =>
        matchesLifeAreaFilter(block.life_area, lifeAreaFilter),
      ),
    [dayPlan?.scheduled_blocks, lifeAreaFilter],
  );
  const runningFocus = (dayPlan?.scheduled_blocks ?? []).find(
    (block) => block.block_type === "focus" && isRunning(block),
  );
  const hasRunningFocus = Boolean(runningFocus);
  const filteredTaskRailTasks = useMemo(
    () =>
      (dayPlan?.unscheduled_tasks ?? []).filter((task) =>
        matchesLifeAreaFilter(task.life_area, lifeAreaFilter),
      ),
    [dayPlan?.unscheduled_tasks, lifeAreaFilter],
  );
  const visibleSuggestedBlockIndices = useMemo(() => {
    if (!plan || lifeAreaFilter === "all") return undefined;
    const visible: number[] = [];
    plan.blocks.forEach((block, index) => {
      if (
        matchesLifeAreaFilter(block.life_area ?? "personal", lifeAreaFilter)
      ) {
        visible.push(index);
      }
    });
    return visible;
  }, [plan, lifeAreaFilter]);

  const [highlightedBlockIndex, setHighlightedBlockIndex] = useState<
    number | null
  >(null);

  // Calculate resolved count for bulk bar
  const resolvedCount = plan
    ? Object.values(blockStatuses).filter(
        (status) => status === "accepted" || status === "rejected",
      ).length
    : 0;
  const hasPendingBlocks = plan
    ? Object.values(blockStatuses).some((status) => status === "pending") ||
      plan.blocks.length > Object.keys(blockStatuses).length
    : false;
  // The board handoff stays a suggestion: show the quiet context line only
  // while its ghost blocks are still waiting for the user's decision.
  const showBoardSuggestionNote =
    fromBoard && handoffTaskCount > 0 && Boolean(plan) && hasPendingBlocks;
  // A handoff with nothing on TODAY's board must say so instead of silently
  // landing on the plain planner (QA round 4 F-03).
  const showNothingToPlace = fromBoard && handoffTaskCount === 0;
  const skippedTaskCount = plan?.skipped_tasks.length ?? 0;

  const showSetupCard = settings?.show_planner_setup !== false;

  if (loading || !dayPlan) {
    return (
      <div className="flex h-full min-h-0 items-center justify-center">
        <p className="text-label text-text-muted">Loading planner...</p>
      </div>
    );
  }

  const handleDismissSetup = () => {
    updateSettings({ show_planner_setup: false });
  };

  return (
    <div className="relative h-full min-h-0">
      {/* Main planner layout. The Workspace owns drag-and-drop; the grid
          renders scheduled blocks with their own edit affordances. */}
      <WorkspaceDnd
        onDragEnd={handleWorkspaceDragEnd}
        renderOverlay={(active) => renderPlannerOverlay(active, taskMap)}
      >
        <div
          className={`flex h-full ${showSetupCard ? "opacity-25" : "opacity-100"} transition-opacity duration-300`}
        >
          {/* Left: Task Rail */}
          <div className="hidden md:block group-data-[conversation=open]:hidden">
            <TaskRail
              unscheduledTasks={filteredTaskRailTasks}
              guidelines={dayPlan.guidelines}
              selectedDate={selectedDate}
            />
          </div>

          {/* Center: Time Grid */}
          <div className="flex-1 min-w-0 bg-bg-page flex flex-col relative">
            <PlannerHeader
              selectedDate={selectedDate}
              onSelectDate={setSelectedDate}
              onStartFocus={startFocus}
              hasRunningFocus={hasRunningFocus}
              isStartingFocus={isStarting}
              startFocusError={startError}
              runningFocusId={runningFocus?.id}
              onFinishFocus={handleFinishFocus}
              isFinishingFocus={isFinishing}
              finishFocusError={finishError}
            />

            <div className="border-b border-border-subtle px-4 py-2">
              <div className="flex items-center gap-2">
                <span className="text-micro uppercase tracking-wider text-text-dim">
                  View
                </span>
                {LIFE_AREA_FILTERS.map((filter) => (
                  <button
                    key={filter.value}
                    type="button"
                    onClick={() => setLifeAreaFilter(filter.value)}
                    className={`rounded-full border px-3 py-1 text-label transition-colors ${
                      lifeAreaFilter === filter.value
                        ? "border-accent-gold bg-bg-card text-text-primary shadow-sm"
                        : "border-border-default bg-bg-page text-text-muted hover:text-text-primary"
                    }`}
                    aria-pressed={lifeAreaFilter === filter.value}
                  >
                    {filter.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Loading state */}
            {loading && (
              <div className="flex-1 flex items-center justify-center">
                <p className="text-label text-text-muted">Loading...</p>
              </div>
            )}

            {/* Error state (day plan load error) */}
            {!loading && error && (
              <div className="flex-1 flex items-center justify-center px-6">
                <div className="bg-bg-card border border-border-default rounded-md p-4 max-w-sm">
                  <h2 className="text-accent-red font-medium text-sm">
                    Couldn&apos;t load your plan
                  </h2>
                  <p className="text-sm text-text-muted mt-1">
                    Check your connection and try again.
                  </p>
                  <button
                    type="button"
                    onClick={() => refetch()}
                    className="text-xs text-accent-gold hover:underline mt-2"
                  >
                    Retry
                  </button>
                </div>
              </div>
            )}

            {/* Suggestion error — quiet and retryable; nothing is placed */}
            {!loading && !error && suggestError && !isSuggesting && (
              <div
                data-testid="suggest-error"
                className="flex items-center justify-between gap-3 rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-secondary"
              >
                <span>
                  Couldn&apos;t build a suggestion from your board. Nothing was
                  placed.
                </span>
                <button
                  type="button"
                  onClick={() => suggest(handoffTaskIds ?? undefined)}
                  className="shrink-0 rounded-md border border-border-default px-2 py-1 text-label text-accent-gold hover:bg-bg-page"
                >
                  Try again
                </button>
              </div>
            )}

            {/* Bulk approve bar */}
            {!loading && !error && plan && hasPendingBlocks && (
              <BulkApproveBar
                totalBlocks={plan.blocks.length}
                resolvedCount={resolvedCount}
                isApproving={isWriteInFlight}
                onApproveAll={approveAll}
                onRejectAll={rejectAll}
              />
            )}

            {/* A suggested-block write that failed stays pending; say so
                instead of showing a false ✓ (nothing is placed on failure). */}
            {!loading && !error && plan && acceptError ? (
              <div
                data-testid="accept-error"
                role="alert"
                className="flex items-center justify-between gap-3 rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-secondary"
              >
                <span className="text-accent-red">{acceptError}</span>
                <button
                  type="button"
                  onClick={clearAcceptError}
                  className="shrink-0 rounded-md border border-border-default px-2 py-1 text-label text-text-muted hover:bg-bg-page"
                >
                  Dismiss
                </button>
              </div>
            ) : null}

            {showBoardSuggestionNote ? (
              <p
                data-testid="board-proposal-note"
                className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-secondary"
              >
                From your board — review the suggested plan. Nothing is placed
                until you accept.
              </p>
            ) : null}

            {showNothingToPlace ? (
              <p
                data-testid="board-empty-note"
                className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-secondary"
              >
                Nothing on today&apos;s board to place.
              </p>
            ) : null}

            {skippedTaskCount > 0 ? (
              <p
                data-testid="suggest-skipped-note"
                className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-muted"
              >
                {skippedTaskCount} task{skippedTaskCount === 1 ? "" : "s"}{" "}
                didn&apos;t fit today — still in the rail.
              </p>
            ) : null}

            {/* Time grid with data */}
            {!loading && !error && (
              <TimeGrid
                scheduledBlocks={filteredScheduledBlocks}
                gcalEvents={dayPlan?.gcal_events ?? []}
                digitalWellbeing={dayPlan?.digital_wellbeing}
                selectedDate={selectedDate}
                goals={goals}
                onCreateSlot={createSlot}
                onResizeBlock={(id, newEndsAt) =>
                  updateSlot({ id, data: { ends_at: newEndsAt } })
                }
                onUpdateBlock={(id, data) => updateSlot({ id, data })}
                onCompleteBlock={handleCompleteBlock}
                finishedBlockId={finishedBlockId}
                onFinishedEditorClosed={clearFinishedBlock}
                onFinishedSlotUpdate={handleFinishedSlotUpdate}
                highlightBlockId={highlightBlockId}
                suggestedBlocks={plan?.blocks}
                visibleSuggestedBlockIndices={visibleSuggestedBlockIndices}
                blockStatuses={blockStatuses}
                acceptingBlockIndices={acceptingBlockIndices}
                onAcceptBlock={acceptBlock}
                onRejectBlock={rejectBlock}
                onHoverSuggestedBlock={setHighlightedBlockIndex}
                highlightedBlockIndex={highlightedBlockIndex}
                taskMap={taskMap}
              />
            )}
          </div>

          {/* Right: Planner rail — Guidelines + digital wellbeing */}
          <div className="hidden md:block group-data-[conversation=open]:hidden">
            <PlannerRail
              guidelines={dayPlan.guidelines}
              digitalWellbeing={dayPlan.digital_wellbeing}
            />
          </div>
        </div>
      </WorkspaceDnd>

      {/* Setup card overlay */}
      {showSetupCard && (
        <div className="absolute inset-0 flex items-center justify-center z-20">
          <PlannerSetupCard
            hasScheduledBlocks={(dayPlan?.scheduled_blocks ?? []).length > 0}
            onDismiss={handleDismissSetup}
          />
        </div>
      )}

      {/* The check-in push deep link only highlights the block; its tick and
          cancel controls are the resolution. */}

      {notificationMessage && (
        <div className="absolute bottom-4 left-1/2 z-30 -translate-x-1/2 rounded-lg border border-border-default bg-bg-card px-3 py-2 text-sm text-text-primary shadow-floating">
          {notificationMessage}
        </div>
      )}

      {notificationBlock && !notificationAction && (
        <div className="absolute inset-0 z-30 flex items-center justify-center bg-black/20 p-4">
          <div className="w-full max-w-sm rounded-lg border border-border-default bg-bg-card p-4 shadow-floating">
            <p className="text-tiny uppercase tracking-wider text-text-dim">
              Scheduled slot
            </p>
            <p className="mt-1 text-base font-medium text-text-primary">
              {notificationBlock.title}
            </p>
            <p className="mt-1 text-sm text-text-muted">
              {notificationBlock.ends_at
                ? timeRangeOf(notificationBlock)
                : `${timePart(notificationBlock.starts_at)} – Running`}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={requestSnooze}
                className="rounded-md border border-border-default px-3 py-1.5 text-sm text-text-muted"
              >
                Snooze
              </button>
              <button
                type="button"
                onClick={requestCancel}
                className="rounded-md bg-bg-button-primary px-3 py-1.5 text-sm text-text-oncard-dark"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {notificationBlock && notificationAction === "checkin" && (
        <div className="absolute inset-0 z-30 flex items-center justify-center bg-black/20 p-4">
          <div className="w-full max-w-md">
            <SessionFeedbackForm
              blockId={notificationBlock.id}
              mode="focus_checkin"
              tasks={notificationBlock.tasks}
              onSaved={() => {
                setNotificationMessage("Focus check-in saved.");
                clearAction();
              }}
              onClose={clearAction}
            />
          </div>
        </div>
      )}

      {focusCheckinBlockId && (
        <div className="absolute inset-0 z-30 flex items-center justify-center bg-black/20 p-4">
          <div className="w-full max-w-md">
            <SessionFeedbackForm
              blockId={focusCheckinBlockId}
              mode="focus_checkin"
              tasks={focusCheckinBlock?.tasks}
              onSaved={() => {
                setNotificationMessage("Focus check-in saved.");
                clearFocusCheckin();
              }}
              onClose={clearFocusCheckin}
            />
          </div>
        </div>
      )}
    </div>
  );
}
