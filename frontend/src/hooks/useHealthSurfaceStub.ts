import { useCallback, useSyncExternalStore } from "react";

/**
 * STAND-IN for the generic surfaces hook (#576).
 *
 * Issue 3 (#573) is building `UserSettings.surfaces = {home: [...], health: [...]}`
 * and a `useSurface("health")` hook. It is not on main yet, so Health is built
 * against this same shape and the orchestrator swaps the import at merge time:
 *
 *   `useHealthSurface()`  ->  `useSurface("health")`
 *
 * Assumed shape of the real hook: `{ items, add, remove, isLoading }`, where an
 * item is `{ id, view_id, props }`, `add(view_id, props)` returns the new item,
 * and `remove(id)` returns a promise. This stub keeps the list in memory only,
 * so nothing is stored until it is replaced.
 */
export interface SurfaceItem {
  id: string;
  view_id: string;
  props: Record<string, unknown>;
}

let items: SurfaceItem[] = [];
const listeners = new Set<() => void>();

function emit(next: SurfaceItem[]) {
  items = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useHealthSurface() {
  const current = useSyncExternalStore(
    subscribe,
    () => items,
    () => items,
  );
  const add = useCallback(
    async (view_id: string, props: Record<string, unknown> = {}) => {
      const item = {
        id: `surface-${Date.now()}-${items.length}`,
        view_id,
        props,
      };
      emit([...items, item]);
      return item;
    },
    [],
  );
  const remove = useCallback(async (id: string) => {
    emit(items.filter((item) => item.id !== id));
  }, []);
  return { items: current, add, remove, isLoading: false };
}

/** Test helper: reset the in-memory list. */
export function resetHealthSurfaceStub(next: SurfaceItem[] = []) {
  emit(next);
}
