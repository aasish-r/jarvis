import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useMemo, useState } from "react";
import { getTask, reorderTask } from "../api/tasks";
import { BulkActionBar, type BulkVerb } from "../components/BulkActionBar";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import { TaskFilterBar } from "../components/TaskFilterBar";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { TaskSelectionProvider } from "../contexts/TaskSelectionContext";
import { TasksWorkspaceProvider } from "../contexts/TasksWorkspaceContext";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useQuotas } from "../hooks/useQuotas";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useTaskFilterState } from "../hooks/useTaskFilterState";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate, getMonday } from "../lib/dates";
import { duePresets, scheduledPresets } from "../lib/taskFilters";
import type { TaskResponse } from "../types/tasks";
import {
  getViewComponent,
  ViewComponentHost,
  WorkspaceView,
} from "../viewComponents";

/** The View Component action id each bulk verb routes to. */
const BULK_ACTIONS: Record<BulkVerb, string> = {
  complete: "bulk_complete",
  reschedule: "bulk_reschedule",
  defer: "bulk_defer",
  priority: "bulk_update",
  life_area: "bulk_update",
  delete: "bulk_delete",
};

/** The verb-specific params a bulk Capability takes, beyond `ids`/filter. */
function verbParams(
  verb: BulkVerb,
  value?: string | number | null,
): Record<string, unknown> {
  switch (verb) {
    case "reschedule":
      return { scheduled_date: value };
    case "defer":
      return { new_date: value };
    case "priority":
      return { set_priority: value };
    case "life_area":
      return { set_life_area: value };
    default:
      return {};
  }
}

export function Tasks() {
  const {
    filter: taskFilter,
    view,
    searchText,
    chips: activeFilters,
    showSearch,
    setPriority,
    setArea,
    setGoal,
    setDue,
    setScheduled,
    setSearch,
    setView,
    clearAll,
    ask,
    parsing,
  } = useTaskFilterState();
  const isBoard = view === "board";
  const lifeAreaFilter = taskFilter.life_area ?? null;
  const priorityFilter = taskFilter.priority ?? null;
  const goalFilter = taskFilter.goal_id ?? null;

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const today = formatLocalDate(new Date());
  const duePresetOptions = useMemo(
    () => duePresets(today, weekStart),
    [today, weekStart],
  );
  const scheduledPresetOptions = useMemo(
    () => scheduledPresets(today, weekStart),
    [today, weekStart],
  );

  const {
    tasks,
    total: weekTotal,
    loading,
    refresh: refreshWeek,
  } = useWeekTasks(weekStart, taskFilter);
  const {
    board,
    total: boardTotal,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks(taskFilter);
  // The week's quota lines. A quota is a cadence, not a row, so it never appears
  // in `tasks`: this derived read is the one line above the columns.
  const { quotas } = useQuotas(weekStart);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());

  const refreshBoth = useCallback(() => {
    void refreshBoard();
    void refreshWeek();
  }, [refreshBoard, refreshWeek]);

  // A similar-task candidate from quick-add is an existing row, so open it in
  // the one detail editor and drop the draft instead of creating a duplicate.
  // A failed read rejects so quick-add can keep the draft and report it.
  async function openSimilarTask(taskId: string) {
    const fetched = await getTask(taskId);
    setDetailTask(fetched);
    setShowQuickAdd(false);
  }

  // The bulk verbs are Capabilities on the current view's allowlist; the list
  // component backs Week and the board backs Board, so both screens invoke the
  // exact Capability the Assistant would.
  const viewComponentId = isBoard ? "tasks.board" : "tasks.list";
  const viewActions = getViewComponent(viewComponentId)?.actions;
  const { invoke, pendingById, resultFor } = useViewActionInvoker(
    viewComponentId,
    viewActions,
  );
  // The invoker keys pending/result state by the item id; using the action id
  // keeps a staged delete's notice from colouring a later Complete.
  const deleteResult = resultFor("bulk_delete");
  const bulkNotice =
    pendingById.bulk_delete || deleteResult?.status === "pending"
      ? "Confirm the delete in the panel."
      : null;

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, index) => {
        const date = new Date(monday);
        date.setDate(date.getDate() + index);
        return formatLocalDate(date);
      }),
    [monday],
  );
  const tasksByDay = useMemo(() => {
    const result: Record<string, TaskResponse[]> = Object.fromEntries(
      days.map((date) => [date, []]),
    );
    for (const task of tasks) {
      // Week is the adherence surface: a system-closed (Missed) occurrence keeps
      // its day's evidence, while a user's own skip keeps today's hiding.
      const hiddenUserSkip = task.status === "skipped" && task.missed !== true;
      if (!hiddenUserSkip && task.scheduled_date && result[task.scheduled_date])
        result[task.scheduled_date].push(task);
    }
    return result;
  }, [days, tasks]);
  // X is what this view actually renders; Y is the same view's own pool from
  // `X-Total-Count`, so a filter reads "Showing 6 of 20" not "6 of 43".
  const shownCount = useMemo(() => {
    if (isBoard)
      return Object.values(board).reduce(
        (sum, column) => sum + column.length,
        0,
      );
    return Object.values(tasksByDay).reduce((sum, day) => sum + day.length, 0);
  }, [isBoard, board, tasksByDay]);

  // The ids this view renders, so "Select all" targets exactly what the user
  // can see rather than the whole filter server-side.
  const shownTaskIds = useMemo(() => {
    if (isBoard)
      return Object.values(board)
        .flat()
        .map((task) => task.id);
    return Object.values(tasksByDay)
      .flat()
      .map((task) => task.id);
  }, [isBoard, board, tasksByDay]);

  const allShownSelected =
    shownTaskIds.length > 0 && shownTaskIds.every((id) => selectedIds.has(id));

  const dueRange = {
    after: taskFilter.due_after ?? null,
    before: taskFilter.due_before ?? null,
  };
  const scheduledRange = {
    after: taskFilter.scheduled_after ?? null,
    before: taskFilter.scheduled_before ?? null,
  };

  const toggleSelect = useCallback((taskId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(taskId)) next.delete(taskId);
      else next.add(taskId);
      return next;
    });
  }, []);

  function clearSelection() {
    setSelectedIds(new Set());
  }

  /** Select every task this view shows, or drop them all once all are ticked. */
  function toggleSelectAll() {
    if (allShownSelected) clearSelection();
    else setSelectedIds(new Set(shownTaskIds));
  }

  /**
   * Route a bulk verb through the current view's allowlisted Capability, acting
   * on exactly the ticked tasks. Non-destructive verbs auto-apply and clear the
   * selection; a destructive delete returns `pending`, so the bar keeps the
   * selection and the notice shows the confirmation prompt.
   */
  async function runBulkAction(verb: BulkVerb, value?: string | number | null) {
    const params = { ids: [...selectedIds], ...verbParams(verb, value) };
    const actionId = BULK_ACTIONS[verb];
    try {
      const result = await invoke(actionId, actionId, params);
      if (result?.status === "executed") {
        clearSelection();
        refreshBoth();
      }
    } catch {
      // The write may have persisted server-side even when the response is
      // lost, so reconcile both surfaces rather than staying stale.
      refreshBoth();
    }
  }

  const handleWeekDragEnd = useCallback(
    async (event: DragEndEvent) => {
      const source = event.active.data.current as
        | Record<string, unknown>
        | undefined;
      const target = event.over?.data.current as
        | Record<string, unknown>
        | undefined;
      if (!source || !target) return;
      const task = source.task as TaskResponse;
      const targetTask = target.task as TaskResponse | undefined;
      if (
        source.type === "scheduled" &&
        target.type === "scheduled" &&
        targetTask &&
        targetTask.scheduled_date === task.scheduled_date &&
        targetTask.id !== task.id
      ) {
        const dayTasks = tasksByDay[task.scheduled_date ?? ""] ?? [];
        const fromIndex = dayTasks.findIndex((item) => item.id === task.id);
        const toIndex = dayTasks.findIndex((item) => item.id === targetTask.id);
        if (fromIndex >= 0 && toIndex >= 0)
          await reorderTask(
            task.id,
            toIndex > fromIndex
              ? { after_task_id: targetTask.id }
              : { before_task_id: targetTask.id },
          );
        return;
      }
      if (target.zone === "day") {
        const date = target.date as string;
        if (source.type === "backlog") schedule({ task, date });
        else if (source.type === "scheduled" && task.scheduled_date !== date)
          reschedule({ task, date });
      } else if (target.zone === "backlog" && source.type === "scheduled") {
        unschedule({ task });
      }
    },
    [reschedule, schedule, tasksByDay, unschedule],
  );

  // The bar is present only while tasks are ticked, and acts on exactly them.
  const showBulkBar = selectedIds.size > 0;

  return (
    <TasksWorkspaceProvider openTaskDetail={setDetailTask}>
      <TaskSelectionProvider
        selectedIds={selectedIds}
        onToggle={toggleSelect}
        onClear={clearSelection}
      >
        <div className={isBoard ? "flex h-full min-h-0 flex-col" : "pb-8"}>
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-baseline gap-4">
              <div
                className="hidden items-baseline gap-1 md:flex"
                role="tablist"
                aria-label="Tasks view"
              >
                {(["week", "board"] as const).map((option) => (
                  <button
                    key={option}
                    role="tab"
                    aria-selected={view === option}
                    onClick={() => {
                      // The other surface may not show the selected ids, so
                      // start clean.
                      clearSelection();
                      setView(option);
                    }}
                    className={`px-1 font-serif text-hero font-normal tracking-tight transition-colors ${view === option ? "text-text-primary" : "text-text-disabled hover:text-text-muted"}`}
                  >
                    {option === "week" ? "Week" : "Board"}
                  </button>
                ))}
              </div>
              {isBoard && (
                <span className="text-xs text-text-dim">by status</span>
              )}
            </div>
            <button
              onClick={() => setShowQuickAdd(true)}
              className="rounded-md bg-text-primary px-4 py-2 text-xs font-medium text-bg-page"
            >
              + Add
            </button>
          </div>
          <TaskFilterBar
            priority={priorityFilter}
            onPriorityChange={setPriority}
            due={dueRange}
            onDueChange={setDue}
            duePresets={duePresetOptions}
            scheduled={scheduledRange}
            onScheduledChange={setScheduled}
            scheduledPresets={scheduledPresetOptions}
            search={searchText}
            onSearchChange={setSearch}
            onSearchSubmit={(text) => void ask(text)}
            parsing={parsing}
            interpreted={showSearch}
            shown={shownCount}
            total={isBoard ? boardTotal : weekTotal}
            activeFilters={activeFilters}
            onClearAll={clearAll}
            onSelectAll={shownTaskIds.length > 0 ? toggleSelectAll : undefined}
            allSelected={allShownSelected}
          >
            {([null, "work", "personal"] as const).map((area) => (
              <button
                key={area ?? "all"}
                type="button"
                onClick={() => setArea(area)}
                className={`rounded-full border px-3 py-1.5 text-label transition-colors ${lifeAreaFilter === area ? "border-accent-gold bg-accent-gold-pale text-text-primary" : "border-transparent bg-bg-chip text-text-muted hover:bg-border-subtle"}`}
              >
                {area === null ? "All" : area === "work" ? "Work" : "Personal"}
              </button>
            ))}
            <GoalFilterBar
              value={goalFilter}
              onChange={setGoal}
              lifeArea={lifeAreaFilter}
            />
          </TaskFilterBar>
          {isBoard ? (
            <WorkspaceView onAction={() => void refreshBoard()}>
              {boardLoading ? (
                <p className="text-sm italic text-text-dim">Loading tasks…</p>
              ) : (
                <ViewComponentHost
                  form="workspace"
                  componentId="tasks.board"
                  payload={{ board }}
                  onOpenDetail={(task: TaskResponse) => setDetailTask(task)}
                  onActionComplete={() => void refreshBoard()}
                />
              )}
            </WorkspaceView>
          ) : (
            <WorkspaceDnd onDragEnd={handleWeekDragEnd}>
              <div className="mx-auto max-w-[640px]">
                {quotas.length > 0 ? (
                  <ul
                    data-testid="week-quota-summary"
                    aria-label="Quotas this week"
                    className="mb-2 flex flex-col gap-1"
                  >
                    {quotas.map((quota) => (
                      <li
                        key={quota.series_id}
                        className="text-tiny text-text-muted"
                      >
                        <span className="text-text-primary">{quota.title}</span>
                        {" · "}
                        {quota.progress_label}
                      </li>
                    ))}
                  </ul>
                ) : null}
                <WeekStrip weekStart={monday} />
                {loading ? (
                  <p className="text-sm italic text-text-dim">Loading tasks…</p>
                ) : (
                  days
                    .filter(
                      (date) =>
                        (tasksByDay[date]?.length ?? 0) > 0 || date >= today,
                    )
                    .map((date) => (
                      <DaySection
                        key={date}
                        date={date}
                        tasks={tasksByDay[date] ?? []}
                        isToday={date === today}
                        onUpdate={() => void refreshWeek()}
                        onOpenDetail={setDetailTask}
                      />
                    ))
                )}
              </div>
            </WorkspaceDnd>
          )}
          {showQuickAdd && (
            <QuickAddModal
              onClose={() => setShowQuickAdd(false)}
              onCreated={() => {
                setShowQuickAdd(false);
                refreshBoth();
              }}
              onOpenTask={(taskId) => void openSimilarTask(taskId)}
            />
          )}
          {detailTask && (
            <TaskDetailModal
              task={detailTask}
              onClose={() => setDetailTask(null)}
              onUpdate={refreshBoth}
            />
          )}
          {showBulkBar && bulkNotice && (
            <p
              role="status"
              className="fixed bottom-20 left-1/2 z-40 -translate-x-1/2 rounded-md bg-bg-card px-3 py-1.5 text-label text-text-secondary shadow-floating"
            >
              {bulkNotice}
            </p>
          )}
          {showBulkBar && (
            <BulkActionBar
              selectedCount={selectedIds.size}
              onAction={(verb, value) => void runBulkAction(verb, value)}
              onClear={clearSelection}
            />
          )}
        </div>
      </TaskSelectionProvider>
    </TasksWorkspaceProvider>
  );
}

export default Tasks;
