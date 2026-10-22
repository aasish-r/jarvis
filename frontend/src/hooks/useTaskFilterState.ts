import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { parseTaskFilter } from "../api/tasks";
import {
  applyParsedToParams,
  buildChips,
  hasInterpretation,
  parseTaskFilterParams,
  writeTaskFilterParams,
  type TaskFilterChip,
  type TaskFilterDateWindow,
  type TasksView,
} from "../lib/taskFilterUrl";
import type { LifeArea } from "../types/api";
import type { ParsedTaskFilter, TaskFilter } from "../types/tasks";
import { useDebouncedValue } from "./useDebouncedValue";
import { useGoals } from "./useGoals";

/** The task-filter state a page reads: the predicate plus its URL controls. */
export interface TaskFilterState {
  /** The debounced predicate every task read consumes. */
  filter: TaskFilter;
  /** The selected surface, from `?view=board` (default `week`). */
  view: TasksView;
  /** What the search box shows: a held sentence, else the raw `q` param. */
  searchText: string;
  /** The active-filter summary chips, with their removers. */
  chips: TaskFilterChip[];
  /** True once a sentence's interpretation is showing, so the trigger reads "Re-ask". */
  showSearch: boolean;
  setPriority: (priority: number | null) => void;
  setArea: (area: LifeArea | null) => void;
  setGoal: (goalId: string | null) => void;
  setDue: (range: TaskFilterDateWindow) => void;
  setScheduled: (range: TaskFilterDateWindow) => void;
  setSearch: (value: string) => void;
  setView: (next: TasksView) => void;
  /** Clear every filter, chip, and the held sentence, without re-parsing. */
  clearAll: () => void;
  /** Replace the filter params with an already-parsed predicate. */
  applyParsed: (parsed: ParsedTaskFilter) => void;
  /** Parse a sentence and apply it, falling back to plain text. */
  ask: (text: string) => Promise<void>;
  /** True while a sentence is being interpreted. */
  parsing: boolean;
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

  // The sentence a user asked Jarvis stays in the box after its interpretation
  // replaces the query, so they can re-ask or edit it.
  const [askedSentence, setAskedSentence] = useState<string | null>(null);
  const [parsing, setParsing] = useState(false);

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
      setAskedSentence(null);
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

  const setSearch = useCallback(
    (value: string) =>
      mutateParams((params) => writeTaskFilterParams(params, { q: value })),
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

  const applyParsed = useCallback(
    (parsedFilter: ParsedTaskFilter) => {
      const params = new URLSearchParams(searchParams);
      applyParsedToParams(params, parsedFilter);
      setSearchParams(params, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const clearAll = useCallback(
    () => mutateParams((params) => applyParsedToParams(params, {})),
    [mutateParams],
  );

  const ask = useCallback(
    async (text: string) => {
      const sentence = text.trim();
      if (!sentence) return;
      setAskedSentence(sentence);
      setParsing(true);
      let interpreted: ParsedTaskFilter;
      try {
        interpreted = await parseTaskFilter(sentence);
      } catch {
        interpreted = {};
      } finally {
        setParsing(false);
      }
      // An uninterpretable sentence is not an error: it falls back to plain text.
      applyParsed(
        hasInterpretation(interpreted) ? interpreted : { query: sentence },
      );
    },
    [applyParsed],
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
  const clearSearch = useCallback(() => setSearch(""), [setSearch]);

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
    searchText: askedSentence ?? parsed.search,
    chips,
    showSearch: askedSentence !== null,
    setPriority,
    setArea,
    setGoal,
    setDue,
    setScheduled,
    setSearch,
    setView,
    clearAll,
    applyParsed,
    ask,
    parsing,
  };
}
