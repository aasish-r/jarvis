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
import { FeedbackModal } from "../components/FeedbackModal";
import { RecurrenceScopeDialog } from "../components/RecurrenceScopeDialog";
import { ResolutionSheet } from "../components/ResolutionSheet";
import { SessionFeedbackForm } from "../components/SessionFeedbackForm";
import { PlanErrorCard } from "../components/PlanErrorCard";
import { PlanLoadingOverlay } from "../components/PlanLoadingOverlay";
import { PlannerHeader } from "../components/PlannerHeader";
import { PlannerSetupCard } from "../components/PlannerSetupCard";
import { ReasoningRail } from "../components/ReasoningRail";
import { TaskRail } from "../components/TaskRail";
import { TimeGrid } from "../components/TimeGrid";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { useAiPlan } from "../hooks/useAiPlan";
import { useAuth } from "../hooks/useAuth";
import { useDayPlan } from "../hooks/useDayPlan";
import { usePlannerSlots } from "../hooks/usePlannerSlots";
import { usePlannerDragReschedule } from "../hooks/usePlannerDragReschedule";
import { usePlannerNotificationActions } from "../hooks/usePlannerNotificationActions";
import { useSlotCompletion } from "../hooks/useSlotCompletion";
import { useFocusSession } from "../hooks/useFocusSession";
import { useSettings } from "../hooks/useSettings";
import { useGoals } from "../hooks/useGoals";
import { todayLocalIso } from "../lib/dates";
import { localDate, timePart, timeRangeOf } from "../lib/plannerSlots";
import { targetFromBlock, type ResolutionTarget } from "../lib/resolution";
import { buildTaskMap } from "../lib/resolveTaskTitle";
import { isRunning } from "../lib/slotStatus";
import { ViewComponentHost } from "../viewComponents";
import type { LifeArea } from "../types/api";
import type {
  AiPlanResponse,
  RecurrenceScope,
  TimeBlockOut,
} from "../types/planner";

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
 * The drag overlay for a scheduled planner slot. Backlog tasks return `null` so
 * `WorkspaceDnd` falls back to its default task chip; scheduled blocks render a
 * small slot preview because a task chip would be misleading.
 */
function renderPlannerOverlay(active: Record<string, unknown>): ReactNode {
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
  const [resolveTarget, setResolveTarget] = useState<ResolutionTarget | null>(
    null,
  );
  const generatedFromJournal = useRef(false);
  const generatedFromBoard = useRef(false);
  // The board handoff places its first proposal once (after a tradeoff answer
  // if one came first); a ref guards StrictMode/double effects and re-renders.
  const boardHandoffStarted = useRef(false);
  const boardHandoffPlaced = useRef(false);
  const [boardPlacedNotice, setBoardPlacedNotice] = useState(false);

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
  const {
    createSlot,
    updateSlot,
    updateSlotAsync,
    deleteSlot,
    completeSlotAsync,
  } = usePlannerSlots(selectedDate);
  const {
    startFocus,
    finishFocus,
    isStarting,
    isFinishing,
    startError,
    finishError,
  } = useFocusSession(selectedDate);
  const { settings, update: updateSettings } = useSettings();
  const { user } = useAuth();
  const { data: goals = [] } = useGoals();

  // AI plan state
  const {
    generate,
    isGenerating,
    generateError,
    generateResult,
    proposal,
    blockStatuses,
    acceptBlock,
    rejectBlock,
    approveAll,
    rejectAll,
  } = useAiPlan(selectedDate, user?.id ?? "");

  const handleDragEnd = usePlannerDragReschedule({
    selectedDate,
    createSlot,
    updateSlot,
  });

  const {
    handleCompleteBlock,
    handleFinishFocus,
    handleFinishedSlotUpdate,
    finishedBlockId,
    focusCheckinBlockId,
    clearFinishedBlock,
    clearFocusCheckin,
    beginFocusCheckin,
  } = useSlotCompletion({
    completeSlotAsync,
    updateSlotAsync,
    finishFocus,
    refetch,
  });

  const {
    notificationMessage,
    setNotificationMessage,
    notificationBlock,
    notificationAction,
    requestSnooze,
    requestCancel,
    clearAction,
  } = usePlannerNotificationActions({ dayPlan, refetch });

  useEffect(() => {
    if (
      searchParams.get("from") !== "journal" ||
      generatedFromJournal.current ||
      !dayPlan
    )
      return;
    generatedFromJournal.current = true;
    generate();
  }, [dayPlan, generate, searchParams]);

  // `?from=board` — the whiteboard handoff. It carries TODAY's task ids in
  // manual order through route state and runs the existing AI plan flow once;
  // the proposal then lives in the normal Planner UI (accept/reject + grid).
  // A direct ?from=board load with no state stays unchanged.
  const handoffTaskIds =
    (location.state as { taskIds?: string[] } | null)?.taskIds ?? null;

  useEffect(() => {
    if (
      searchParams.get("from") !== "board" ||
      generatedFromBoard.current ||
      !dayPlan ||
      !handoffTaskIds ||
      handoffTaskIds.length === 0
    )
      return;
    generatedFromBoard.current = true;
    boardHandoffStarted.current = true;
    generate(undefined, handoffTaskIds);
  }, [dayPlan, generate, handoffTaskIds, searchParams]);

  // "Put today on the calendar" should place the day, not just propose it. Once
  // the first board-generated proposal arrives (after a tradeoff question if
  // one came first), place all pending blocks through the normal approve path;
  // the grid stays fully draggable/editable. Plain and journal loads never set
  // `boardHandoffStarted`, so they keep the proposal-only behaviour.
  useEffect(() => {
    if (!boardHandoffStarted.current || boardHandoffPlaced.current) return;
    if (generateResult?.error || generateResult?.question) return;
    if (!generateResult?.proposal || !proposal) return;
    boardHandoffPlaced.current = true;
    // The state update rides the async placement so it is not a synchronous
    // setState in an effect.
    void Promise.resolve(approveAll()).then(() => setBoardPlacedNotice(true));
  }, [generateResult, proposal, approveAll]);

  // `?slot_id=<id>&action=resolve` — the end-of-slot check-in deep link (#209
  // emits it). It opens the resolution sheet for a block of the selected day
  // and clears the query, so a reload cannot reopen it.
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
    queueMicrotask(() => setResolveTarget(targetFromBlock(block)));
  }, [
    dayPlan,
    searchParams,
    selectedDate,
    setNotificationMessage,
    setSearchParams,
  ]);

  // Build id-to-title map for proposed block title resolution
  const taskMap = useMemo(
    () => buildTaskMap(dayPlan?.unscheduled_tasks ?? []),
    [dayPlan?.unscheduled_tasks],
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
  const visibleProposedBlockIndices = useMemo(() => {
    if (!proposal || lifeAreaFilter === "all") return undefined;
    const visible: number[] = [];
    proposal.blocks.forEach((block, index) => {
      if (
        matchesLifeAreaFilter(block.life_area ?? "personal", lifeAreaFilter)
      ) {
        visible.push(index);
      }
    });
    return visible;
  }, [proposal, lifeAreaFilter]);

  const [deleteTarget, setDeleteTarget] = useState<TimeBlockOut | null>(null);
  const [highlightedBlockIndex, setHighlightedBlockIndex] = useState<
    number | null
  >(null);
  const [aiPlanDismissed, setAiPlanDismissed] = useState(false);
  const [feedbackTarget, setFeedbackTarget] = useState<number | null>(null);

  // Derive AI plan error from generateError or error response (no effect needed)
  // Hide while generating or dismissed
  const aiPlanError: AiPlanResponse | null =
    aiPlanDismissed || isGenerating
      ? null
      : generateError
        ? {
            error: true,
            violations: [],
            attempts: 0,
            message: generateError.message,
          }
        : generateResult?.error
          ? generateResult
          : null;

  // Calculate resolved count for bulk bar
  const resolvedCount = proposal
    ? Object.values(blockStatuses).filter(
        (s) => s === "accepted" || s === "rejected",
      ).length
    : 0;
  const hasPendingBlocks = proposal
    ? Object.values(blockStatuses).some((s) => s === "pending") ||
      proposal.blocks.length > Object.keys(blockStatuses).length
    : false;

  const showSetupCard = settings?.show_planner_setup !== false;

  const handleDeleteBlock = useCallback(
    (id: string, scope?: RecurrenceScope) => {
      const block = (dayPlan?.scheduled_blocks ?? []).find(
        (item) => item.id === id,
      );
      if (!scope && block?.series_id) {
        setDeleteTarget(block);
        return;
      }
      deleteSlot(id, scope);
    },
    [dayPlan?.scheduled_blocks, deleteSlot],
  );

  const handleResolveBlock = useCallback(
    (block: TimeBlockOut) => setResolveTarget(targetFromBlock(block)),
    [],
  );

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
      {/* Main planner layout. The Workspace owns drag-and-drop; a Pane that
          renders `planner.dayPlan` carries no drag affordances. */}
      <WorkspaceDnd
        onDragEnd={handleDragEnd}
        renderOverlay={renderPlannerOverlay}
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

            {/* AI plan error card */}
            {!loading && !error && aiPlanError && (
              <PlanErrorCard
                violations={aiPlanError.violations ?? []}
                message={aiPlanError.message}
                onRetry={() => {
                  setAiPlanDismissed(false); // Allow new errors to show after retry
                  generate();
                }}
                onDismiss={() => setAiPlanDismissed(true)}
              />
            )}

            {/* Bulk approve bar */}
            {!loading && !error && proposal && hasPendingBlocks && (
              <BulkApproveBar
                totalBlocks={proposal.blocks.length}
                resolvedCount={resolvedCount}
                onApproveAll={approveAll}
                onRejectAll={rejectAll}
              />
            )}

            {boardPlacedNotice ? (
              <p
                data-testid="board-handoff-placed"
                className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 text-body-sm text-text-secondary"
              >
                Placed on your calendar — drag to adjust.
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
                onDeleteBlock={handleDeleteBlock}
                onResizeBlock={(id, newEndsAt) =>
                  updateSlot({ id, data: { ends_at: newEndsAt } })
                }
                onUpdateBlock={(id, data) => updateSlot({ id, data })}
                onCompleteBlock={handleCompleteBlock}
                onResolveBlock={handleResolveBlock}
                finishedBlockId={finishedBlockId}
                onFinishedEditorClosed={clearFinishedBlock}
                onFinishedSlotUpdate={handleFinishedSlotUpdate}
                proposedBlocks={proposal?.blocks}
                visibleProposedBlockIndices={visibleProposedBlockIndices}
                blockStatuses={blockStatuses}
                onAcceptBlock={acceptBlock}
                onRejectBlock={(index) => setFeedbackTarget(index)}
                onHoverProposedBlock={setHighlightedBlockIndex}
                highlightedBlockIndex={highlightedBlockIndex}
                taskMap={taskMap}
              />
            )}

            {/* Loading overlay during AI generation */}
            <PlanLoadingOverlay visible={isGenerating} />
          </div>

          {/* Right: Reasoning Rail with Plan My Day button + proposal reasoning */}
          <div className="hidden md:block group-data-[conversation=open]:hidden">
            <ReasoningRail
              guidelines={dayPlan.guidelines}
              digitalWellbeing={dayPlan.digital_wellbeing}
              proposal={proposal}
              blockStatuses={blockStatuses}
              unscheduledTasks={dayPlan.unscheduled_tasks}
              visibleProposedBlockIndices={visibleProposedBlockIndices}
              onHoverBlock={setHighlightedBlockIndex}
              highlightedBlockIndex={highlightedBlockIndex}
              onGenerate={() => generate()}
              isGenerating={isGenerating}
              hasProposal={!!proposal}
              softWarnings={generateResult?.soft_warnings}
              question={generateResult?.question}
              onAnswerQuestion={(answer) =>
                // Keep the board's ordered selection through the tradeoff
                // round-trip; a plain/journal answer still passes no ids.
                generate(
                  answer,
                  boardHandoffStarted.current
                    ? (handoffTaskIds ?? undefined)
                    : undefined,
                )
              }
              proposalView={
                proposal ? (
                  <ViewComponentHost
                    componentId="planner.dayPlan"
                    payload={{
                      date: selectedDate,
                      proposal,
                      task_titles: taskMap,
                      soft_warnings: generateResult?.soft_warnings,
                      visible_block_indices: visibleProposedBlockIndices,
                    }}
                  />
                ) : null
              }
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

      {/* The one resolution surface for an ended, unresolved block (#208) */}
      {resolveTarget && (
        <ResolutionSheet
          target={resolveTarget}
          onClose={() => setResolveTarget(null)}
          onDoneFocus={(target) => {
            beginFocusCheckin(target.refId);
            refetch();
          }}
          onResolved={(message) => {
            setNotificationMessage(message ?? "Resolved.");
            refetch();
          }}
        />
      )}

      {/* Scope question when deleting a recurring occurrence */}
      {deleteTarget && (
        <RecurrenceScopeDialog
          open
          action="delete"
          occurrenceDate={localDate(deleteTarget.starts_at) ?? ""}
          occurrenceTime={timePart(deleteTarget.starts_at)}
          onSelect={(scope) => {
            deleteSlot(deleteTarget.id, scope);
            setDeleteTarget(null);
          }}
          onClose={() => setDeleteTarget(null)}
        />
      )}

      {/* Feedback modal for reject reason capture (mounted only when active) */}
      {feedbackTarget !== null && (
        <FeedbackModal
          onSubmit={(reason) => {
            rejectBlock(feedbackTarget, reason);
            setFeedbackTarget(null);
          }}
          onSkip={() => {
            rejectBlock(feedbackTarget);
            setFeedbackTarget(null);
          }}
        />
      )}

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
