import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  type ReactNode,
} from "react";

/**
 * The multi-select state a Tasks Workspace flows down to its cards. Board and
 * Week share one instance so a selection survives a view switch, and the cards
 * read it directly instead of threading props through the View Component host.
 * Selection is always available — there is no select-mode toggle — and outside a
 * provider the value is a no-op, so the same BoardCard/TaskCard still render in
 * the Conversation's Side Panel unchanged.
 */
export interface TaskSelectionValue {
  /** Ids currently selected, shared across the Board and Week surfaces. */
  selectedIds: Set<string>;
  /** Add or remove one task from the selection. */
  toggle: (taskId: string) => void;
  /** Drop the entire selection. */
  clear: () => void;
  /** Whether a task is currently selected. */
  isSelected: (taskId: string) => boolean;
}

const DEFAULT_VALUE: TaskSelectionValue = {
  selectedIds: new Set(),
  toggle: () => {},
  clear: () => {},
  isSelected: () => false,
};

const TaskSelectionContext = createContext<TaskSelectionValue>(DEFAULT_VALUE);

export function TaskSelectionProvider({
  selectedIds,
  onToggle,
  onClear,
  children,
}: {
  selectedIds: Set<string>;
  onToggle: (taskId: string) => void;
  onClear: () => void;
  children: ReactNode;
}) {
  const isSelected = useCallback(
    (taskId: string) => selectedIds.has(taskId),
    [selectedIds],
  );
  const value = useMemo<TaskSelectionValue>(
    () => ({ selectedIds, toggle: onToggle, clear: onClear, isSelected }),
    [selectedIds, onToggle, onClear, isSelected],
  );

  return (
    <TaskSelectionContext.Provider value={value}>
      {children}
    </TaskSelectionContext.Provider>
  );
}

/** The current selection, or a no-op value outside a Tasks Workspace. */
// eslint-disable-next-line react-refresh/only-export-components
export function useTaskSelection(): TaskSelectionValue {
  return useContext(TaskSelectionContext);
}
