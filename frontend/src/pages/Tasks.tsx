import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { listOpenTasks } from "../api/tasks";
import { QuickAddModal } from "../components/QuickAddModal";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { TasksWorkspaceProvider } from "../contexts/TasksWorkspaceContext";
import { useBacklog } from "../hooks/useBacklog";
import { useBoardTasks } from "../hooks/useBoardTasks";
import { formatLocalDate } from "../lib/dates";
import type { TaskResponse } from "../types/tasks";
import type { TaskListViewItem } from "../viewComponents";
import {
  getViewComponent,
  TaskBacklogView,
  TaskBoardView,
  TaskListView,
  TaskTodayView,
  WorkspaceView,
} from "../viewComponents";

type TasksWorkspaceView = "list" | "board" | "backlog" | "today";

const VIEWS: { key: TasksWorkspaceView; label: string }[] = [
  { key: "list", label: "List" },
  { key: "board", label: "Board" },
  { key: "backlog", label: "Backlog" },
  { key: "today", label: "Today" },
];

function parseView(value: string | null): TasksWorkspaceView {
  return value === "list" ||
    value === "board" ||
    value === "backlog" ||
    value === "today"
    ? value
    : "board";
}

/**
 * The Tasks Workspace. It composes the registered `tasks.list` / `tasks.board` /
 * `tasks.backlog` / `tasks.today` View Components so the Pane and the Workspace
 * share one implementation; the heavy affordances (detail editor, quick add,
 * and drag-and-drop) live only here. The route deep-links into it and `?view=`
 * selects the section.
 */
export function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view = parseView(searchParams.get("view"));
  const today = formatLocalDate(new Date());

  const [detailTask, setDetailTask] = useState<TaskResponse | null>(null);
  const [showQuickAdd, setShowQuickAdd] = useState(false);

  const {
    data: openTasks = [],
    isLoading: listLoading,
    refetch: refreshList,
  } = useQuery({ queryKey: ["openTasks"], queryFn: listOpenTasks });

  const {
    board,
    loading: boardLoading,
    refresh: refreshBoard,
  } = useBoardTasks();

  const {
    tasks: backlog,
    loading: backlogLoading,
    refresh: refreshBacklog,
  } = useBacklog();

  const todayTasks = useMemo(
    () => (board.scheduled ?? []).filter((t) => t.scheduled_date === today),
    [board.scheduled, today],
  );

  const refreshAll = useCallback(() => {
    void refreshList();
    void refreshBoard();
    void refreshBacklog();
  }, [refreshList, refreshBoard, refreshBacklog]);

  const openTaskDetail = useCallback((task: TaskListViewItem) => {
    setDetailTask(task as TaskResponse);
  }, []);

  function setView(next: TasksWorkspaceView) {
    const params = new URLSearchParams(searchParams);
    if (next === "board") params.delete("view");
    else params.set("view", next);
    setSearchParams(params, { replace: true });
  }

  const listDef = getViewComponent("tasks.list");
  const boardDef = getViewComponent("tasks.board");
  const backlogDef = getViewComponent("tasks.backlog");
  const todayDef = getViewComponent("tasks.today");

  return (
    <TasksWorkspaceProvider openTaskDetail={openTaskDetail}>
      <div
        className={
          view === "board"
            ? "flex flex-col h-[calc(100vh-100px)]"
            : "max-w-[640px] mx-auto"
        }
      >
        <div className="mb-4 flex items-center justify-between gap-4">
          <div
            className="flex items-baseline gap-1"
            role="tablist"
            aria-label="Tasks view"
          >
            {VIEWS.map(({ key, label }) => (
              <button
                key={key}
                role="tab"
                aria-selected={view === key}
                onClick={() => setView(key)}
                className={`font-serif text-hero font-normal tracking-tight px-1 transition-colors ${
                  view === key
                    ? "text-text-primary"
                    : "text-text-disabled hover:text-text-muted"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            onClick={() => setShowQuickAdd(true)}
            className="bg-text-primary text-bg-page px-4 py-2 rounded-md text-xs font-medium"
          >
            + Add
          </button>
        </div>

        <WorkspaceView onAction={refreshAll}>
          {view === "list" &&
            (listLoading ? (
              <p className="text-text-dim text-sm italic">Loading tasks…</p>
            ) : (
              <TaskListView
                payload={{ tasks: openTasks }}
                componentId={listDef?.id}
                actions={listDef?.actions}
                onOpenDetail={openTaskDetail}
                onActionComplete={refreshAll}
              />
            ))}

          {view === "board" &&
            (boardLoading ? (
              <p className="text-text-dim text-sm italic">Loading board…</p>
            ) : (
              <TaskBoardView
                payload={{ board }}
                componentId={boardDef?.id}
                actions={boardDef?.actions}
                onOpenDetail={openTaskDetail}
                onActionComplete={refreshAll}
              />
            ))}

          {view === "backlog" &&
            (backlogLoading ? (
              <p className="text-text-dim text-sm italic">Loading backlog…</p>
            ) : (
              <TaskBacklogView
                payload={{ tasks: backlog }}
                componentId={backlogDef?.id}
                actions={backlogDef?.actions}
                onOpenDetail={openTaskDetail}
                onActionComplete={refreshAll}
              />
            ))}

          {view === "today" && (
            <TaskTodayView
              payload={{ date: today, tasks: todayTasks }}
              componentId={todayDef?.id}
              actions={todayDef?.actions}
              onOpenDetail={openTaskDetail}
              onActionComplete={refreshAll}
            />
          )}
        </WorkspaceView>

        {showQuickAdd && (
          <QuickAddModal
            onClose={() => setShowQuickAdd(false)}
            onCreated={() => {
              setShowQuickAdd(false);
              refreshAll();
            }}
          />
        )}

        {detailTask && (
          <TaskDetailModal
            task={detailTask}
            onClose={() => setDetailTask(null)}
            onUpdate={refreshAll}
          />
        )}
      </div>
    </TasksWorkspaceProvider>
  );
}

// Retained for the route's default export contract.
export default Tasks;
