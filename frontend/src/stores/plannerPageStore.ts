import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";

interface PlannerPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
}

let state: PlannerPageState = {
  onDragEnd: null,
};
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export const plannerPageStore = {
  register(handlers: Partial<PlannerPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() {
    state = { onDragEnd: null };
    emit();
  },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function usePlannerPageStore() {
  return useSyncExternalStore(
    plannerPageStore.subscribe,
    plannerPageStore.getSnapshot,
  );
}
