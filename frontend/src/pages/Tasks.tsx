import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { parseTaskFilter, reorderTask } from "../api/tasks";
import { BulkActionBar } from "../components/BulkActionBar";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import {
  TaskFilterBar,
  type ActiveTaskFilter,
} from "../components/TaskFilterBar";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { WorkspaceDnd } from "../components/WorkspaceDnd";
import { TaskSelectionProvider } from "../contexts/TaskSelectionContext";
import { TasksWorkspaceProvider } from "../contexts/TasksWorkspaceContext";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useDebouncedValue } from "../hooks/useDebouncedValue";
import { useGoals } from "../hooks/useGoals";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import {
  DUE_PRESET_LABELS,
  duePresetFilter,
  formatFilterBound,
  parseDuePreset,
  parseScheduledPreset,
  SCHEDULED_PRESET_LABELS,
  scheduledPresetFilter,
  type DuePreset,
  type ScheduledPreset,
} from "../lib/taskFilters";
import type { LifeArea } from "../types/api";
import type {
  ParsedTaskFilter,
  TaskFilter,
  TaskResponse,
} from "../types/tasks";
import { Button } from "../ui";
import {
  getViewComponent,
  ViewComponentHost,
  WorkspaceView,
} from "../viewComponents";

function getMonday(date: Date): Date {
  const day = date.getDay();
  return new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate() - day + (day === 0 ? -6 : 1),
  );
}

function lifeAreaLabel(area: LifeArea): string {
  return area === "work" ? "Work" : "Personal";
}

/**
 * How to read each parsed field as usable narrowing. Mapped over every
 * `ParsedTaskFilter` key except `status`, which the page never applies, so a
 * new field forces a decision here instead of being silently ignored.
 */
const INTERPRETATION_FIELDS: Record<
  Exclude<keyof ParsedTaskFilter, "status">,
  (filter: ParsedTaskFilter) => boolean
> = {
  priority: (filter) => filter.priority != null,
  life_area: (filter) => Boolean(filter.life_area),
  goal_id: (filter) => Boolean(filter.goal_id),
  due_after: (filter) => Boolean(filter.due_after),
  due_before: (filter) => Boolean(filter.due_before),
  scheduled_after: (filter) => Boolean(filter.scheduled_after),
  scheduled_before: (filter) => Boolean(filter.scheduled_before),
  created_after: (filter) => Boolean(filter.created_after),
  created_before: (filter) => Boolean(filter.created_before),
  unscheduled: (filter) => Boolean(filter.unscheduled),
  query: (filter) => Boolean(filter.query?.trim()),
};

/** Whether a parse produced any usable narrowing at all. */
function hasInterpretation(filter: ParsedTaskFilter): boolean {
  return Object.values(INTERPRETATION_FIELDS).some((present) =>
    present(filter),
  );
}

export function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") === "board" ? "board" : "week";
  const isBoard = view === "board";
  const goalFilter = searchParams.get("goal");
  const areaParam = searchParams.get("area");
  const lifeAreaFilter: LifeArea | null =
    areaParam === "work" || areaParam === "personal" ? areaParam : null;
  const priorityParam = searchParams.get("priority");
  const parsedPriority = priorityParam
    ? Number.parseInt(priorityParam, 10)
    : Number.NaN;
  const priorityFilter =
    parsedPriority >= 1 && parsedPriority <= 5 ? parsedPriority : null;
  const dueFilter = parseDuePreset(searchParams.get("due"));
  const dueBefore = searchParams.get("due_before");
  const dueAfter = searchParams.get("due_after");
  const scheduledFilter = parseScheduledPreset(searchParams.get("scheduled"));
  const scheduledBefore = searchParams.get("scheduled_before");
  const scheduledAfter = searchParams.get("scheduled_after");
  const createdBefore = searchParams.get("created_before");
  const createdAfter = searchParams.get("created_after");
  const unscheduledFilter = searchParams.get("unscheduled") === "true";
  const searchFilter = searchParams.get("q") ?? "";
  const debouncedSearch = useDebouncedValue(searchFilter, 250);
  const { data: goals } = useGoals();
  // The sentence a user asked Jarvis stays in the box even after its
  // interpretation replaces the query, so they can re-ask or edit it.
  const [askedSentence, setAskedSentence] = useState<string | null>(null);
  const [parsing, setParsing] = useState(false);
  const searchText = askedSentence ?? searchFilter;

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const today = formatLocalDate(new Date());
  const taskFilter = useMemo<TaskFilter>(() => {
    const filter: TaskFilter = {};
    if (priorityFilter) filter.priority = priorityFilter;
    if (lifeAreaFilter) filter.life_area = lifeAreaFilter;
    if (goalFilter) filter.goal_id = goalFilter;
    if (dueFilter)
      Object.assign(filter, duePresetFilter(dueFilter, today, weekStart));
    else {
      if (dueAfter) filter.due_after = dueAfter;
      if (dueBefore) filter.due_before = dueBefore;
      if (unscheduledFilter) filter.unscheduled = true;
    }
    if (scheduledFilter)
      Object.assign(
        filter,
        scheduledPresetFilter(scheduledFilter, today, weekStart),
      );
    else {
      if (scheduledAfter) filter.scheduled_after = scheduledAfter;
      if (scheduledBefore) filter.scheduled_before = scheduledBefore;
    }
    if (createdAfter) filter.created_after = createdAfter;
    if (createdBefore) filter.created_before = createdBefore;
    const q = debouncedSearch.trim();
    if (q) filter.q = q;
    return filter;
  }, [
    priorityFilter,
    lifeAreaFilter,
    goalFilter,
    dueFilter,
    dueAfter,
    dueBefore,
    unscheduledFilter,
    scheduledFilter,
    scheduledAfter,
    scheduledBefore,
    createdAfter,
    createdBefore,
    debouncedSearch,
    today,
    weekStart,
  ]);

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
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());

  // The bulk verbs are Capabilities on the current view's allowlist; the list
  // component backs Week and the board backs Board, so both screens invoke the
  // exact Capability the Assistant would.
  const viewComponentId = isBoard ? "tasks.board" : "tasks.list";
  const viewActions = getViewComponent(viewComponentId)?.actions;
  const { invoke, busyKey, pendingById, resultFor } = useViewActionInvoker(
    viewComponentId,
    viewActions,
  );
  // The invoker keys pending/result state by the item id; using the action id
  // keeps a staged delete's notice from colouring a later Complete.
  const deleteResult = resultFor("bulk_delete");
  const bulkNotice =
    pendingById.bulk_delete || deleteResult?.status === "pending"
      ? "Confirm the delete in the panel."
      : deleteResult?.status === "blocked"
        ? (deleteResult.message ?? "Bulk actions are turned off in settings.")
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
      if (
        task.status !== "skipped" &&
        task.scheduled_date &&
        result[task.scheduled_date]
      )
        result[task.scheduled_date].push(task);
    }
    return result;
  }, [days, tasks]);
  const shownCount = useMemo(() => {
    if (isBoard)
      return Object.values(board).reduce(
        (sum, column) => sum + column.length,
        0,
      );
    return Object.values(tasksByDay).reduce((sum, day) => sum + day.length, 0);
  }, [isBoard, board, tasksByDay]);

  const activeFilters: ActiveTaskFilter[] = [];
  if (priorityFilter)
    activeFilters.push({
      key: "priority",
      label: `Priority: P${priorityFilter}`,
      onRemove: () => setPriorityFilter(null),
    });
  if (lifeAreaFilter)
    activeFilters.push({
      key: "area",
      label: `Life area: ${lifeAreaLabel(lifeAreaFilter)}`,
      onRemove: () => setLifeAreaFilter(null),
    });
  if (goalFilter) {
    const goalName = goals?.find((goal) => goal.id === goalFilter)?.name;
    activeFilters.push({
      key: "goal",
      label: goalName ? `Goal: ${goalName}` : "Goal",
      onRemove: () => setGoalFilter(null),
    });
  }
  if (dueFilter)
    activeFilters.push({
      key: "due",
      label: DUE_PRESET_LABELS[dueFilter],
      onRemove: () => setDueFilter(null),
    });
  else {
    if (dueBefore)
      activeFilters.push({
        key: "due_before",
        label: `Due before ${formatFilterBound(dueBefore)}`,
        onRemove: () => clearFilterWindow("due_before"),
      });
    if (dueAfter)
      activeFilters.push({
        key: "due_after",
        label: `Due after ${formatFilterBound(dueAfter)}`,
        onRemove: () => clearFilterWindow("due_after"),
      });
    if (unscheduledFilter)
      activeFilters.push({
        key: "unscheduled",
        label: "Unscheduled",
        onRemove: () => clearFilterWindow("unscheduled"),
      });
  }
  if (scheduledFilter)
    activeFilters.push({
      key: "scheduled",
      label: SCHEDULED_PRESET_LABELS[scheduledFilter],
      onRemove: () => setScheduledFilter(null),
    });
  else {
    if (scheduledBefore)
      activeFilters.push({
        key: "scheduled_before",
        label: `Scheduled before ${formatFilterBound(scheduledBefore)}`,
        onRemove: () => clearFilterWindow("scheduled_before"),
      });
    if (scheduledAfter)
      activeFilters.push({
        key: "scheduled_after",
        label: `Scheduled: ${formatFilterBound(scheduledAfter)}`,
        onRemove: () => clearFilterWindow("scheduled_after"),
      });
  }
  if (createdBefore)
    activeFilters.push({
      key: "created_before",
      label: `Created before ${formatFilterBound(createdBefore)}`,
      onRemove: () => clearFilterWindow("created_before"),
    });
  if (createdAfter)
    activeFilters.push({
      key: "created_after",
      label: `Created: ${formatFilterBound(createdAfter)}`,
      onRemove: () => clearFilterWindow("created_after"),
    });
  if (searchFilter.trim())
    activeFilters.push({
      key: "q",
      label: `Search: “${searchFilter}”`,
      onRemove: () => setSearchFilter(""),
    });

  function setView(next: "week" | "board") {
    const params = new URLSearchParams(searchParams);
    if (next === "board") params.set("view", "board");
    else params.delete("view");
    // The other surface may not show the selected ids, so start clean.
    setSelectedIds(new Set());
    setSearchParams(params, { replace: true });
  }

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

  function toggleSelectMode() {
    if (selectMode) setSelectedIds(new Set());
    setSelectMode(!selectMode);
  }

  /**
   * Route a bulk verb through the current view's allowlisted Capability with
   * the selected ids. Non-destructive verbs auto-apply and clear the selection;
   * a destructive delete returns `pending`, so the bar keeps the selection and
   * shows the confirmation prompt.
   */
  async function runBulkAction(
    actionId: string,
    extra: Record<string, unknown> = {},
  ) {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    try {
      const result = await invoke(actionId, actionId, { ids, ...extra });
      if (result?.status === "executed") {
        setSelectedIds(new Set());
        void refreshBoard();
        void refreshWeek();
      }
    } catch {
      // The write may have persisted server-side even when the response is
      // lost, so reconcile both surfaces rather than staying stale.
      void refreshBoard();
      void refreshWeek();
    }
  }

  // Editing any filter drops the held sentence: the parsed interpretation is
  // no longer intact, so the bar returns to the "Ask" state without re-parsing.
  function setGoalFilter(goalId: string | null) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    if (goalId) params.set("goal", goalId);
    else params.delete("goal");
    setSearchParams(params, { replace: true });
  }

  function setLifeAreaFilter(area: LifeArea | null) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    if (area) params.set("area", area);
    else params.delete("area");
    setSearchParams(params, { replace: true });
  }

  function setPriorityFilter(priority: number | null) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    if (priority) params.set("priority", String(priority));
    else params.delete("priority");
    setSearchParams(params, { replace: true });
  }

  function setDueFilter(due: DuePreset | null) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    params.delete("due_before");
    params.delete("due_after");
    params.delete("unscheduled");
    if (due) params.set("due", due);
    else params.delete("due");
    setSearchParams(params, { replace: true });
  }

  function setScheduledFilter(scheduled: ScheduledPreset | null) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    params.delete("scheduled_after");
    params.delete("scheduled_before");
    if (scheduled) params.set("scheduled", scheduled);
    else params.delete("scheduled");
    setSearchParams(params, { replace: true });
  }

  function clearFilterWindow(
    key:
      | "due_before"
      | "due_after"
      | "scheduled_before"
      | "scheduled_after"
      | "created_before"
      | "created_after"
      | "unscheduled",
  ) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    params.delete(key);
    setSearchParams(params, { replace: true });
  }

  function setSearchFilter(value: string) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    if (value) params.set("q", value);
    else params.delete("q");
    setSearchParams(params, { replace: true });
  }

  /**
   * Replace the filter params with a sentence's interpretation so the chips,
   * summary, and count all reflect it. The sentence is the whole predicate, so
   * any existing manual filters are cleared.
   */
  function applyParsedFilter(parsed: ParsedTaskFilter) {
    const params = new URLSearchParams(searchParams);
    for (const key of [
      "priority",
      "area",
      "goal",
      "due",
      "due_before",
      "due_after",
      "scheduled",
      "scheduled_before",
      "scheduled_after",
      "created_before",
      "created_after",
      "unscheduled",
      "q",
    ])
      params.delete(key);
    if (parsed.priority != null)
      params.set("priority", String(parsed.priority));
    if (parsed.life_area) params.set("area", parsed.life_area);
    if (parsed.goal_id) params.set("goal", parsed.goal_id);
    if (parsed.unscheduled) params.set("unscheduled", "true");
    else {
      if (parsed.due_after) params.set("due_after", parsed.due_after);
      if (parsed.due_before) params.set("due_before", parsed.due_before);
      if (parsed.scheduled_after)
        params.set("scheduled_after", parsed.scheduled_after);
      if (parsed.scheduled_before)
        params.set("scheduled_before", parsed.scheduled_before);
    }
    if (parsed.created_after) params.set("created_after", parsed.created_after);
    if (parsed.created_before)
      params.set("created_before", parsed.created_before);
    const q = parsed.query?.trim();
    if (q) params.set("q", q);
    setSearchParams(params, { replace: true });
  }

  async function askJarvis(text: string) {
    const sentence = text.trim();
    if (!sentence) return;
    setAskedSentence(sentence);
    setParsing(true);
    let parsed: ParsedTaskFilter;
    try {
      parsed = await parseTaskFilter(sentence);
    } catch {
      parsed = {};
    } finally {
      setParsing(false);
    }
    // An uninterpretable sentence is not an error: it falls back to plain text.
    applyParsedFilter(hasInterpretation(parsed) ? parsed : { query: sentence });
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

  return (
    <TasksWorkspaceProvider openTaskDetail={setDetailTask}>
      <TaskSelectionProvider
        selectable={selectMode}
        selectedIds={selectedIds}
        onToggle={toggleSelect}
      >
        <div className={isBoard ? "flex h-full min-h-0 flex-col" : "py-8"}>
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
                    onClick={() => setView(option)}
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
            onPriorityChange={setPriorityFilter}
            due={dueFilter}
            onDueChange={setDueFilter}
            scheduled={scheduledFilter}
            onScheduledChange={setScheduledFilter}
            search={searchText}
            onSearchChange={setSearchFilter}
            onSearchSubmit={(text) => void askJarvis(text)}
            parsing={parsing}
            interpreted={askedSentence !== null}
            shown={shownCount}
            total={isBoard ? boardTotal : weekTotal}
            activeFilters={activeFilters}
            trailing={
              <Button
                variant={selectMode ? "gold-outline" : "ghost"}
                size="sm"
                aria-pressed={selectMode}
                onClick={toggleSelectMode}
              >
                Select
              </Button>
            }
          >
            {([null, "work", "personal"] as const).map((area) => (
              <button
                key={area ?? "all"}
                type="button"
                onClick={() => setLifeAreaFilter(area)}
                className={`rounded-full border px-3 py-1.5 text-label transition-colors ${lifeAreaFilter === area ? "border-accent-gold bg-accent-gold-pale text-text-primary" : "border-transparent bg-bg-chip text-text-muted hover:bg-border-subtle"}`}
              >
                {area === null ? "All" : area === "work" ? "Work" : "Personal"}
              </button>
            ))}
            <GoalFilterBar
              value={goalFilter}
              onChange={setGoalFilter}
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
                void refreshBoard();
                void refreshWeek();
              }}
            />
          )}
          {detailTask && (
            <TaskDetailModal
              task={detailTask}
              onClose={() => setDetailTask(null)}
              onUpdate={() => {
                void refreshBoard();
                void refreshWeek();
              }}
            />
          )}
          {selectedIds.size > 0 && (
            <BulkActionBar
              count={selectedIds.size}
              busy={busyKey !== null}
              notice={bulkNotice}
              onComplete={() => void runBulkAction("bulk_complete")}
              onPriority={(priority) =>
                void runBulkAction("bulk_update", { set_priority: priority })
              }
              onLifeArea={(life_area) =>
                void runBulkAction("bulk_update", { set_life_area: life_area })
              }
              onReschedule={(scheduled_date) =>
                void runBulkAction("bulk_reschedule", { scheduled_date })
              }
              onDefer={(new_date) =>
                void runBulkAction("bulk_defer", { new_date })
              }
              onDelete={() => void runBulkAction("bulk_delete")}
              onClear={clearSelection}
            />
          )}
        </div>
      </TaskSelectionProvider>
    </TasksWorkspaceProvider>
  );
}

export default Tasks;
