import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";
import type { TaskResponse } from "../types/tasks";

interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: TaskResponse) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
  /**
   * Phase 6 Plan 03 (UI-SPEC I-03 / D-06):
   * Flag a board card for the 200ms fade-out completion animation.
   * Optional — TaskBoard registers this when mounted. Consumers (e.g.
   * TaskDetailModal) call it immediately before invoking completeTask so the
   * card fades from the source column before the data refetch removes it.
   */
  flashCompleting: ((taskId: string) => void) | null;
}

let state: TasksPageState = {
  onDragEnd: null,
  openTaskDetail: null,
  removeSuggestion: null,
  flashCompleting: null,
};
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export const tasksPageStore = {
  register(handlers: Partial<TasksPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() {
    state = {
      onDragEnd: null,
      openTaskDetail: null,
      removeSuggestion: null,
      flashCompleting: null,
    };
    emit();
  },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function useTasksPageStore() {
  return useSyncExternalStore(
    tasksPageStore.subscribe,
    tasksPageStore.getSnapshot,
  );
}
