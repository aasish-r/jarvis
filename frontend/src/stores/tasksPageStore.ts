import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";
import type { Task } from "../types/api";

interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
}

let state: TasksPageState = {
  onDragEnd: null,
  openTaskDetail: null,
  removeSuggestion: null,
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
    state = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null };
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
