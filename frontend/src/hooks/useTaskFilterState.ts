import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import {
  applyParsedToParams,
  buildChips,
  parseTaskFilterParams,
  writeTaskFilterParams,
  type TaskFilterChip,
  type TaskFilterDateWindow,
  type TasksView,
} from "../lib/taskFilterUrl";
import type { LifeArea } from "../types/api";
import type { TaskFilter } from "../types/tasks";
import { useDebouncedValue } from "./useDebouncedValue";
import { useGoals } from "./useGoals";

/** The task-filter state a page reads: the predicate plus its URL controls. */
export interface TaskFilterState {
  /** The debounced predicate every task read consumes. */
  filter: TaskFilter;
  /** The selected surface, from `?view=board` (default `week`). */
  view: TasksView;
  /** The active-filter summary chips, with their removers. */
  chips: TaskFilterChip[];
  setPriority: (priority: number | null) => void;
  setArea: (area: LifeArea | null) => void;
  setGoal: (goalId: string | null) => void;
  setDue: (range: TaskFilterDateWindow) => void;
  setScheduled: (range: TaskFilterDateWindow) => void;
  setView: (next: TasksView) => void;
  /** Clear every filter, chip, and the held sentence, without re-parsing. */
  clearAll: () => void;
}

/**
 * Owns the task page's URL filter state. The page keeps only what it renders;
 * this hook hides the param codec, the search debounce, the natural-language
 * fallback, the chip copy, and the rule that any manual edit drops the held
 * sentence (manual edit wins).
 */
export function useTaskFilterState(): TaskFilterState {
  const [searchParams, setSearchParams] = useSearchParams();
  const { data: goals } = useGoals();

  const parsed = useMemo(
    () => parseTaskFilterParams(searchParams),
    [searchParams],
  );
  const debouncedSearch = useDebouncedValue(parsed.search, 250);

  // The request reads the debounced text, while the URL and chip keep the raw
  // value so typing feels immediate.
  const filter = useMemo<TaskFilter>(() => {
    const next = { ...parsed.filter };
    delete next.q;
    const q = debouncedSearch.trim();
    if (q) next.q = q;
    return next;
  }, [parsed.filter, debouncedSearch]);

  /** Apply a param mutation and drop the held sentence (manual edit wins). */
  const mutateParams = useCallback(
    (mutate: (params: URLSearchParams) => void) => {
      const params = new URLSearchParams(searchParams);
      mutate(params);
      setSearchParams(params, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const setPriority = useCallback(
    (priority: number | null) =>
      mutateParams((params) => writeTaskFilterParams(params, { priority })),
    [mutateParams],
  );

  const setArea = useCallback(
    (area: LifeArea | null) =>
      mutateParams((params) =>
        writeTaskFilterParams(params, { life_area: area }),
      ),
    [mutateParams],
  );

  const setGoal = useCallback(
    (goalId: string | null) =>
      mutateParams((params) =>
        writeTaskFilterParams(params, { goal_id: goalId }),
      ),
    [mutateParams],
  );

  const setDue = useCallback(
    (range: TaskFilterDateWindow) =>
      mutateParams((params) =>
        writeTaskFilterParams(params, {
          due_after: range.after,
          due_before: range.before,
        }),
      ),
    [mutateParams],
  );

  const setScheduled = useCallback(
    (range: TaskFilterDateWindow) =>
      mutateParams((params) =>
        writeTaskFilterParams(params, {
          scheduled_after: range.after,
          scheduled_before: range.before,
        }),
      ),
    [mutateParams],
  );

  const setView = useCallback(
    (next: TasksView) => {
      const params = new URLSearchParams(searchParams);
      if (next === "board") params.set("view", "board");
      else params.delete("view");
      setSearchParams(params, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const clearAll = useCallback(
    () => mutateParams((params) => applyParsedToParams(params, {})),
    [mutateParams],
  );

  const clearPriority = useCallback(() => setPriority(null), [setPriority]);
  const clearArea = useCallback(() => setArea(null), [setArea]);
  const clearGoal = useCallback(() => setGoal(null), [setGoal]);
  const clearDue = useCallback(
    () => setDue({ after: null, before: null }),
    [setDue],
  );
  const clearScheduled = useCallback(
    () => setScheduled({ after: null, before: null }),
    [setScheduled],
  );
  const clearCreatedBefore = useCallback(
    () =>
      mutateParams((params) =>
        writeTaskFilterParams(params, { created_before: null }),
      ),
    [mutateParams],
  );
  const clearCreatedAfter = useCallback(
    () =>
      mutateParams((params) =>
        writeTaskFilterParams(params, { created_after: null }),
      ),
    [mutateParams],
  );
  const clearSearch = useCallback(
    () => mutateParams((params) => writeTaskFilterParams(params, { q: "" })),
    [mutateParams],
  );

  const goalName = filter.goal_id
    ? goals?.find((goal) => goal.id === filter.goal_id)?.name
    : null;

  const chips = buildChips(filter, {
    goalName,
    searchText: parsed.search,
    clearPriority,
    clearArea,
    clearGoal,
    clearDue,
    clearScheduled,
    clearCreatedBefore,
    clearCreatedAfter,
    clearSearch,
  });

  return {
    filter,
    view: parsed.view,
    chips,
    setPriority,
    setArea,
    setGoal,
    setDue,
    setScheduled,
    setView,
    clearAll,
  };
}
