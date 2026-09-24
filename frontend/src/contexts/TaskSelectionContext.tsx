import { createContext, useContext, useMemo, type ReactNode } from "react";

/**
 * The multi-select state a Tasks Workspace flows down to its cards. Board and
 * Week share one instance so a selection survives a view switch, and the cards
 * read it directly instead of threading props through the View Component host.
 * Outside a provider cards stay presentational (`selectable: false`), so the
 * same BoardCard/TaskCard render in the Conversation's Side Panel unchanged.
 */
export interface TaskSelectionValue {
  /** True while select mode is on, revealing a checkbox on each card. */
  selectable: boolean;
  /** Ids currently selected, shared across the Board and Week surfaces. */
  selectedIds: ReadonlySet<string>;
  /** Add or remove one task from the selection. */
  toggle: (taskId: string) => void;
}

const DEFAULT_VALUE: TaskSelectionValue = {
  selectable: false,
  selectedIds: new Set(),
  toggle: () => {},
};

const TaskSelectionContext = createContext<TaskSelectionValue | null>(null);

export function TaskSelectionProvider({
  selectable,
  selectedIds,
  onToggle,
  children,
}: {
  selectable: boolean;
  selectedIds: ReadonlySet<string>;
  onToggle: (taskId: string) => void;
  children: ReactNode;
}) {
  const value = useMemo<TaskSelectionValue>(
    () => ({ selectable, selectedIds, toggle: onToggle }),
    [selectable, selectedIds, onToggle],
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
  return useContext(TaskSelectionContext) ?? DEFAULT_VALUE;
}
