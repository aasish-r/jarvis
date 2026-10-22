import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { parseTaskFilter, reorderTask } from "../api/tasks";
import { BulkActionBar, type BulkVerb } from "../components/BulkActionBar";
import { DaySection } from "../components/DaySection";
import { GoalFilterBar } from "../components/GoalFilterBar";
import { QuickAddModal } from "../components/QuickAddModal";
import { ResolutionSheet } from "../components/ResolutionSheet";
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
import { targetFromTask, type ResolutionTarget } from "../lib/resolution";
import {
  duePresets,
  formatFilterBound,
  rangeFilterLabel,
  scheduledPresets,
  UNSCHEDULED_PRESET,
} from "../lib/taskFilters";
import type { LifeArea } from "../types/api";
import type {
  ParsedTaskFilter,
  TaskFilter,
  TaskResponse,
} from "../types/tasks";
import { type DateRange } from "../ui";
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
 * The URL params `Clear all` (and a parsed sentence) sweep away. `due` and
 * `scheduled` are legacy preset params no longer written, cleared so an old
 * link cannot resurrect a filter the new controls cannot show.
 */
const FILTER_PARAM_KEYS = [
  "priority",
  "area",
  "goal",
  "due",
  "due_after",
  "due_before",
  "scheduled",
  "scheduled_after",
  "scheduled_before",
  "created_after",
  "created_before",
  "unscheduled",
  "q",
] as const;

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
  const dueAfter = searchParams.get("due_after");
  const dueBefore = searchParams.get("due_before");
  const scheduledAfter = searchParams.get("scheduled_after");
  const scheduledBefore = searchParams.get("scheduled_before");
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
  const duePresetOptions = useMemo(
    () => duePresets(today, weekStart),
    [today, weekStart],
  );
  const scheduledPresetOptions = useMemo(
    () => scheduledPresets(today, weekStart),
    [today, weekStart],
  );

  const taskFilter = useMemo<TaskFilter>(() => {
    const filter: TaskFilter = {};
    if (priorityFilter) filter.priority = priorityFilter;
    if (lifeAreaFilter) filter.life_area = lifeAreaFilter;
    if (goalFilter) filter.goal_id = goalFilter;
    if (dueAfter) filter.due_after = dueAfter;
    if (dueBefore) filter.due_before = dueBefore;
    if (scheduledAfter) filter.scheduled_after = scheduledAfter;
    if (scheduledBefore) filter.scheduled_before = scheduledBefore;
    if (unscheduledFilter) filter.unscheduled = true;
    if (createdAfter) filter.created_after = createdAfter;
    if (createdBefore) filter.created_before = createdBefore;
    const q = debouncedSearch.trim();
    if (q) filter.q = q;
    return filter;
  }, [
    priorityFilter,
    lifeAreaFilter,
    goalFilter,
    dueAfter,
    dueBefore,
    scheduledAfter,
    scheduledBefore,
    unscheduledFilter,
    createdAfter,
    createdBefore,
    debouncedSearch,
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
  const [resolveTarget, setResolveTarget] = useState<ResolutionTarget | null>(
    null,
  );
  const [showQuickAdd, setShowQuickAdd] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());

  const refreshBoth = useCallback(() => {
    void refreshBoard();
    void refreshWeek();
  }, [refreshBoard, refreshWeek]);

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
      if (
        task.status !== "skipped" &&
        task.scheduled_date &&
        result[task.scheduled_date]
      )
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

  const dueRange: DateRange = { after: dueAfter, before: dueBefore };
  const scheduledRange: DateRange = {
    after: scheduledAfter,
    before: scheduledBefore,
  };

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
  if (dueAfter || dueBefore)
    activeFilters.push({
      key: "due",
      label: rangeFilterLabel("Due", dueAfter, dueBefore),
      onRemove: () => setDueRange({ after: null, before: null }),
    });
  if (unscheduledFilter)
    activeFilters.push({
      key: "unscheduled",
      label: "Unscheduled",
      onRemove: () => setScheduledRange({ after: null, before: null }),
    });
  if (scheduledAfter || scheduledBefore)
    activeFilters.push({
      key: "scheduled",
      label: rangeFilterLabel("Scheduled", scheduledAfter, scheduledBefore),
      onRemove: () => setScheduledRange({ after: null, before: null }),
    });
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
    clearSelection();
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

  /** Apply a param mutation and drop the held sentence (manual edit wins). */
  function mutateParams(mutate: (params: URLSearchParams) => void) {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    mutate(params);
    setSearchParams(params, { replace: true });
  }

  function setGoalFilter(goalId: string | null) {
    mutateParams((params) => {
      if (goalId) params.set("goal", goalId);
      else params.delete("goal");
    });
  }

  function setLifeAreaFilter(area: LifeArea | null) {
    mutateParams((params) => {
      if (area) params.set("area", area);
      else params.delete("area");
    });
  }

  function setPriorityFilter(priority: number | null) {
    mutateParams((params) => {
      if (priority) params.set("priority", String(priority));
      else params.delete("priority");
    });
  }

  function setDueRange(range: DateRange) {
    mutateParams((params) => {
      if (range.after) params.set("due_after", range.after);
      else params.delete("due_after");
      if (range.before) params.set("due_before", range.before);
      else params.delete("due_before");
    });
  }

  function setScheduledRange(range: DateRange) {
    mutateParams((params) => {
      params.delete("scheduled_after");
      params.delete("scheduled_before");
      params.delete("unscheduled");
      if (range.after === UNSCHEDULED_PRESET) {
        params.set("unscheduled", "true");
        return;
      }
      if (range.after) params.set("scheduled_after", range.after);
      if (range.before) params.set("scheduled_before", range.before);
    });
  }

  function clearFilterWindow(key: "created_before" | "created_after") {
    mutateParams((params) => params.delete(key));
  }

  function setSearchFilter(value: string) {
    mutateParams((params) => {
      if (value) params.set("q", value);
      else params.delete("q");
    });
  }

  /** Clear every filter, every chip, and the held sentence, without re-parsing. */
  function clearAll() {
    setAskedSentence(null);
    const params = new URLSearchParams(searchParams);
    for (const key of FILTER_PARAM_KEYS) params.delete(key);
    setSearchParams(params, { replace: true });
  }

  /**
   * Replace the filter params with a sentence's interpretation so the chips,
   * summary, and count all reflect it. The sentence is the whole predicate, so
   * any existing manual filters are cleared.
   */
  function applyParsedFilter(parsed: ParsedTaskFilter) {
    const params = new URLSearchParams(searchParams);
    for (const key of FILTER_PARAM_KEYS) params.delete(key);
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
            due={dueRange}
            onDueChange={setDueRange}
            duePresets={duePresetOptions}
            scheduled={scheduledRange}
            onScheduledChange={setScheduledRange}
            scheduledPresets={scheduledPresetOptions}
            search={searchText}
            onSearchChange={setSearchFilter}
            onSearchSubmit={(text) => void askJarvis(text)}
            parsing={parsing}
            interpreted={askedSentence !== null}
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
                refreshBoth();
              }}
            />
          )}
          {detailTask && (
            <TaskDetailModal
              task={detailTask}
              onClose={() => setDetailTask(null)}
              onUpdate={refreshBoth}
              onResolve={(task) => {
                // One sheet at a time: the detail modal hands over to it.
                setDetailTask(null);
                setResolveTarget(targetFromTask(task));
              }}
            />
          )}
          {resolveTarget && (
            <ResolutionSheet
              target={resolveTarget}
              onClose={() => setResolveTarget(null)}
              onResolved={() => {
                refreshBoth();
                setResolveTarget(null);
              }}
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
