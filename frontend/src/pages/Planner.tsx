import type { DragEndEvent } from "@dnd-kit/core";
import { useQueryClient } from "@tanstack/react-query";
import {
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";
import { BulkApproveBar } from "../components/BulkApproveBar";
import { FeedbackModal } from "../components/FeedbackModal";
import { RecurrenceScopeDialog } from "../components/RecurrenceScopeDialog";
import { SessionFeedbackForm } from "../components/SessionFeedbackForm";
import { PlanErrorCard } from "../components/PlanErrorCard";
import { PlanLoadingOverlay } from "../components/PlanLoadingOverlay";
import { PlannerHeader } from "../components/PlannerHeader";
import { PlannerSetupCard } from "../components/PlannerSetupCard";
import { ReasoningRail } from "../components/ReasoningRail";
import { TaskRail } from "../components/TaskRail";
import { TimeGrid } from "../components/TimeGrid";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { ToastContext } from "../ui/useToast";
import { useViewActions } from "../viewComponents";
import { useAiPlan } from "../hooks/useAiPlan";
import { useAuth } from "../hooks/useAuth";
import { useDayPlan } from "../hooks/useDayPlan";
import { usePlannerSlots } from "../hooks/usePlannerSlots";
import { useFocusSession } from "../hooks/useFocusSession";
import { useSettings } from "../hooks/useSettings";
import { useGoals } from "../hooks/useGoals";
import { todayLocalIso } from "../lib/dates";
import { cancelSlot, snoozeSlot } from "../api/planner";
import { buildTaskMap } from "../lib/resolveTaskTitle";
import { DayPlanView, getViewComponent } from "../viewComponents";
import type { LifeArea } from "../types/api";
import type {
  AiPlanResponse,
  CompletionOut,
  RecurrenceScope,
  SlotCreateRequest,
  SlotUpdateRequest,
  TaskSummaryOut,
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
  const rawDateParam = searchParams.get("date");
  const selectedDate =
    rawDateParam && isValidIsoDate(rawDateParam) ? rawDateParam : today;
  const [lifeAreaFilter, setLifeAreaFilter] = useState<LifeAreaFilter>("all");
  const generatedFromJournal = useRef(false);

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
  const queryClient = useQueryClient();
  const viewActions = useViewActions();
  const showToast = useContext(ToastContext);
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
    (block) => block.block_type === "focus" && block.status === "in_progress",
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
  const [notificationMessage, setNotificationMessage] = useState<string | null>(
    null,
  );
  const [finishedBlockId, setFinishedBlockId] = useState<string | null>(null);
  const [focusCheckinBlockId, setFocusCheckinBlockId] = useState<string | null>(
    null,
  );
  const handledNotificationAction = useRef<string | null>(null);
  const notificationSlotId = searchParams.get("slot_id");
  const notificationAction = searchParams.get("action");
  const notificationBlock = dayPlan?.scheduled_blocks.find(
    (block) => block.id === notificationSlotId,
  );

  useEffect(() => {
    if (
      !notificationSlotId ||
      !notificationAction ||
      notificationAction === "checkin"
    )
      return;
    if (notificationAction !== "snooze" && notificationAction !== "cancel") {
      queueMicrotask(() =>
        setNotificationMessage(
          "This notification action is no longer available.",
        ),
      );
      return;
    }
    const key = `${notificationSlotId}:${notificationAction}`;
    if (handledNotificationAction.current === key) return;
    handledNotificationAction.current = key;
    const run =
      notificationAction === "snooze"
        ? snoozeSlot(notificationSlotId).then((result) =>
            result.recommend_replan
              ? "Moved 10 minutes later. Consider cancelling or replanning this slot."
              : "Moved 10 minutes later.",
          )
        : cancelSlot(notificationSlotId).then(() => "Slot cancelled.");
    run
      .then((message) => {
        setNotificationMessage(message);
        refetch();
      })
      .catch(() => setNotificationMessage("This slot was already changed."));
  }, [notificationAction, notificationSlotId, refetch]);

  useEffect(() => {
    if (!notificationSlotId || notificationAction !== "checkin" || !dayPlan)
      return;
    if (
      notificationBlock?.block_type === "focus" &&
      notificationBlock.status === "planned"
    )
      return;
    queueMicrotask(() =>
      setNotificationMessage("This slot was already changed."),
    );
    const next = new URLSearchParams(searchParams);
    next.delete("action");
    setSearchParams(next, { replace: true });
  }, [
    dayPlan,
    notificationAction,
    notificationBlock,
    notificationSlotId,
    searchParams,
    setSearchParams,
  ]);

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

  // Compose the registered `planner.dayPlan` Pane so the Workspace and the
  // Conversation render the same day-plan review surface.
  const dayPlanDef = getViewComponent("planner.dayPlan");

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;

      if (!source || !target) return;

      // CASE 1: Rail-to-grid (create slot)
      if (source.type === "backlog" && target.zone === "grid-slot") {
        const task = source.task as TaskSummaryOut;
        const startsAt = target.startsAt as string; // e.g. "09:00"
        const starts_at = `${selectedDate}T${startsAt}:00`;
        const durationMin = task.estimated_minutes || 30;
        // Compute ends_at using string math to avoid timezone conversion
        const [startH, startM] = startsAt.split(":").map(Number);
        const totalMin = startH * 60 + startM + durationMin;
        const endH = String(Math.floor(totalMin / 60) % 24).padStart(2, "0");
        const endM = String(totalMin % 60).padStart(2, "0");
        const ends_at = `${selectedDate}T${endH}:${endM}:00`;

        createSlot({
          block_type: "task",
          source: "manual",
          starts_at,
          ends_at,
          life_area: task.life_area,
          task_ids: [task.id],
          effort_category:
            task.effort_category as SlotCreateRequest["effort_category"],
        });
        return;
      }

      // CASE 2: Grid-to-grid (move block)
      if (
        source.zone === "grid-block" &&
        source.type === "scheduled" &&
        target.zone === "grid-slot"
      ) {
        const block = source.block as TimeBlockOut;
        if (block.status === "in_progress" || !block.ends_at) return;
        const newStartsAt = target.startsAt as string; // e.g. "11:00"
        const newStartsAtIso = `${selectedDate}T${newStartsAt}:00`;

        // Preserve original duration using string math (avoid UTC conversion)
        const origStartTime = block.starts_at.includes("T")
          ? block.starts_at.split("T")[1].slice(0, 5)
          : block.starts_at.slice(0, 5);
        const origEndTime = block.ends_at.includes("T")
          ? block.ends_at.split("T")[1].slice(0, 5)
          : block.ends_at.slice(0, 5);
        const [osH, osM] = origStartTime.split(":").map(Number);
        const [oeH, oeM] = origEndTime.split(":").map(Number);
        const durationMin = oeH * 60 + oeM - (osH * 60 + osM);

        const [nsH, nsM] = newStartsAt.split(":").map(Number);
        const totalMin = nsH * 60 + nsM + durationMin;
        const endH = String(Math.floor(totalMin / 60) % 24).padStart(2, "0");
        const endM = String(totalMin % 60).padStart(2, "0");
        const newEndsAtIso = `${selectedDate}T${endH}:${endM}:00`;

        updateSlot({
          id: block.id,
          data: { starts_at: newStartsAtIso, ends_at: newEndsAtIso },
        });
        return;
      }
    },
    [selectedDate, createSlot, updateSlot],
  );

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

  const handleCompleteBlock = useCallback(
    async (blockId: string) => {
      try {
        if (viewActions) {
          const result = await viewActions.invokeAction(
            "planner.dayCalendar",
            "complete",
            { block_id: blockId },
          );
          if (result.status === "pending") {
            showToast?.({ message: "Confirm this in the panel to finish." });
            return;
          }
          if (result.status === "blocked") {
            showToast?.({
              message: result.message || "That slot can't be completed.",
              tone: "danger",
            });
            return;
          }
          const output = (result.output ?? {}) as Partial<CompletionOut>;
          await queryClient.invalidateQueries({
            queryKey: ["dayPlan", selectedDate],
          });
          const summary =
            typeof output.summary === "string"
              ? output.summary
              : "Done — that counts.";
          const milestone =
            typeof output.milestone === "string" ? output.milestone : null;
          showToast?.({
            message: milestone ? `${summary} ${milestone}` : summary,
          });
          return;
        }

        if (!completeSlotAsync) return;
        const completion = await completeSlotAsync(blockId);
        await queryClient.invalidateQueries({
          queryKey: ["dayPlan", selectedDate],
        });
        showToast?.({
          message: completion.milestone
            ? `${completion.summary} ${completion.milestone}`
            : completion.summary,
        });
      } catch {
        showToast?.({
          message: "Couldn't mark that done. Try again.",
          tone: "danger",
        });
      }
    },
    [
      viewActions,
      showToast,
      queryClient,
      selectedDate,
      completeSlotAsync,
    ],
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

  const handleFinishFocus = (id: string) => {
    finishFocus(id, {
      onSuccess: (block) => {
        setFinishedBlockId(block.id);
        refetch();
      },
    });
  };

  const handleFinishedSlotUpdate = async (
    id: string,
    data: SlotUpdateRequest,
  ) => {
    await updateSlotAsync({ id, data });
    setFinishedBlockId(null);
    setFocusCheckinBlockId(id);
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
                finishedBlockId={finishedBlockId}
                onFinishedEditorClosed={() => setFinishedBlockId(null)}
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
              onAnswerQuestion={(answer) => generate(answer)}
              proposalView={
                proposal && dayPlanDef ? (
                  <DayPlanView
                    payload={{
                      date: selectedDate,
                      proposal,
                      task_titles: taskMap,
                      soft_warnings: generateResult?.soft_warnings,
                      visible_block_indices: visibleProposedBlockIndices,
                    }}
                    componentId={dayPlanDef.id}
                    actions={dayPlanDef.actions}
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

      {/* Scope question when deleting a recurring occurrence */}
      {deleteTarget && (
        <RecurrenceScopeDialog
          open
          action="delete"
          occurrenceDate={deleteTarget.starts_at.slice(0, 10)}
          occurrenceTime={deleteTarget.starts_at.slice(11, 16)}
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
              {notificationBlock.starts_at.slice(11, 16)} –{" "}
              {notificationBlock.ends_at?.slice(11, 16) ?? "Running"}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  const next = new URLSearchParams(searchParams);
                  next.set("action", "snooze");
                  setSearchParams(next, { replace: true });
                }}
                className="rounded-md border border-border-default px-3 py-1.5 text-sm text-text-muted"
              >
                Snooze
              </button>
              <button
                type="button"
                onClick={() => {
                  const next = new URLSearchParams(searchParams);
                  next.set("action", "cancel");
                  setSearchParams(next, { replace: true });
                }}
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
                const next = new URLSearchParams(searchParams);
                next.delete("action");
                setSearchParams(next, { replace: true });
              }}
              onClose={() => {
                const next = new URLSearchParams(searchParams);
                next.delete("action");
                setSearchParams(next, { replace: true });
              }}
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
                setFocusCheckinBlockId(null);
              }}
              onClose={() => setFocusCheckinBlockId(null)}
            />
          </div>
        </div>
      )}
    </div>
  );
}
