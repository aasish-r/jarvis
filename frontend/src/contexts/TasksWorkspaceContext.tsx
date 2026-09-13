import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  type ReactNode,
} from "react";
import type { TaskResponse } from "../types/tasks";

/**
 * The behaviours a Tasks Workspace component registers so its siblings can call
 * them. A View Component is presentational; these are the workspace-scoped
 * hand-offs that previously lived in the deleted global `tasksPageStore`.
 */
interface TasksWorkspaceHandlers {
  /** Fade a board card out while it is being completed (TaskBoardView → TaskDetailModal). */
  flashCompleting: (taskId: string) => void;
  /** Drop a stale plan-week suggestion after it is scheduled (JarvisTasksRail → workspace DnD). */
  removeSuggestion: (taskId: string) => void;
}

export interface TasksWorkspaceValue {
  /** Open the heavy detail editor. Supplied by the Workspace page itself. */
  openTaskDetail: (task: TaskResponse) => void;
  flashCompleting: (taskId: string) => void;
  removeSuggestion: (taskId: string) => void;
  register: (handlers: Partial<TasksWorkspaceHandlers>) => void;
}

const noop = () => {};

const DEFAULT_VALUE: TasksWorkspaceValue = {
  openTaskDetail: noop,
  flashCompleting: noop,
  removeSuggestion: noop,
  register: noop,
};

const TasksWorkspaceContext = createContext<TasksWorkspaceValue | null>(null);

export function TasksWorkspaceProvider({
  openTaskDetail,
  children,
}: {
  openTaskDetail: (task: TaskResponse) => void;
  children: ReactNode;
}) {
  const handlersRef = useRef<TasksWorkspaceHandlers>({
    flashCompleting: noop,
    removeSuggestion: noop,
  });

  const register = useCallback((handlers: Partial<TasksWorkspaceHandlers>) => {
    handlersRef.current = { ...handlersRef.current, ...handlers };
  }, []);

  const flashCompleting = useCallback((taskId: string) => {
    handlersRef.current.flashCompleting(taskId);
  }, []);

  const removeSuggestion = useCallback((taskId: string) => {
    handlersRef.current.removeSuggestion(taskId);
  }, []);

  const value = useMemo<TasksWorkspaceValue>(
    () => ({ openTaskDetail, flashCompleting, removeSuggestion, register }),
    [openTaskDetail, flashCompleting, removeSuggestion, register],
  );

  return (
    <TasksWorkspaceContext.Provider value={value}>
      {children}
    </TasksWorkspaceContext.Provider>
  );
}

/**
 * Tasks Workspace hand-offs. Falls back to no-ops outside a provider so shared
 * components (e.g. the Companion Rail) stay safe and presentational.
 */
// eslint-disable-next-line react-refresh/only-export-components
export function useTasksWorkspace(): TasksWorkspaceValue {
  return useContext(TasksWorkspaceContext) ?? DEFAULT_VALUE;
}
