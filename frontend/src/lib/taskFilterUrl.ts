import type { ParsedTaskFilter, TaskFilter } from "../types/tasks";
import { lifeAreaLabel } from "./lifeArea";
import {
  formatFilterBound,
  rangeFilterLabel,
  UNSCHEDULED_PRESET,
} from "./taskFilters";

/**
 * The URL params `Clear all` (and a parsed sentence) sweep away. `due` and
 * `scheduled` are legacy preset params no longer written, cleared so an old
 * link cannot resurrect a filter the new controls cannot show.
 */
export const FILTER_PARAM_KEYS = [
  "priority",
  "area",
  "goal",
  "due",
  "due_after",
  "due_before",
  "scheduled",
  "scheduled_after",
  "scheduled_before",
  "created_after",
  "created_before",
  "unscheduled",
  "recurring",
  "q",
] as const;

/** The two task surfaces. `week` is the default and omits the `view` param. */
export type TasksView = "week" | "board";

/** A half-open date window, mirroring the picker's `DateRange`. */
export interface TaskFilterDateWindow {
  after: string | null;
  before: string | null;
}

/** One removable chip in the filter bar's active-filter summary. */
export interface TaskFilterChip {
  /** Stable identity for React keys. */
  key: string;
  /** Human label shown in the summary chip. */
  label: string;
  onRemove: () => void;
}

/** What `parseTaskFilterParams` reads out of a task URL. */
export interface ParsedTaskFilterParams {
  /** The structured predicate, including a trimmed `q` when present. */
  filter: TaskFilter;
  /** The surface the URL selects; defaults to `week`. */
  view: TasksView;
  /** The raw `q` param, before debouncing, so the chip and input track typing. */
  search: string;
}

/**
 * The URL param each `TaskFilter` field is written to. `life_area` is `area`
 * and `goal_id` is `goal`; the rest keep their predicate names.
 */
type FilterUrlKey =
  | "priority"
  | "area"
  | "goal"
  | "due_after"
  | "due_before"
  | "scheduled_after"
  | "scheduled_before"
  | "created_after"
  | "created_before"
  | "unscheduled"
  | "recurring"
  | "q";

const FILTER_PARAM_BY_KEY = {
  priority: "priority",
  life_area: "area",
  goal_id: "goal",
  due_after: "due_after",
  due_before: "due_before",
  scheduled_after: "scheduled_after",
  scheduled_before: "scheduled_before",
  created_after: "created_after",
  created_before: "created_before",
  unscheduled: "unscheduled",
  recurring: "recurring",
  q: "q",
} as const satisfies Record<keyof TaskFilter, FilterUrlKey>;

const FILTER_KEYS = Object.keys(FILTER_PARAM_BY_KEY) as (keyof TaskFilter)[];

/**
 * The one group whose writes are mutually exclusive: setting a scheduled window
 * must retire the `unscheduled` flag, and setting `unscheduled` must retire the
 * window. Any write to one member therefore sweeps all three first.
 */
const SCHEDULED_KEYS = [
  "scheduled_after",
  "scheduled_before",
  "unscheduled",
] as const;

/**
 * A patch for `writeTaskFilterParams`: a key present in the patch is written
 * (or deleted when falsy), while an absent key is left alone.
 */
export type TaskFilterParamPatch = Partial<{
  [Key in keyof TaskFilter]: TaskFilter[Key] | null;
}>;

/**
 * Read a task URL into the declarative predicate plus the surface and the raw
 * search text. Invalid enum/priority values are dropped rather than trusted, so
 * a hand-edited URL just narrows less.
 */
export function parseTaskFilterParams(
  params: URLSearchParams,
): ParsedTaskFilterParams {
  const filter: TaskFilter = {};
  const view: TasksView = params.get("view") === "board" ? "board" : "week";

  const priorityParam = params.get("priority");
  const priority = priorityParam
    ? Number.parseInt(priorityParam, 10)
    : Number.NaN;
  if (priority >= 1 && priority <= 5) filter.priority = priority;

  const area = params.get("area");
  if (area === "work" || area === "personal") filter.life_area = area;

  const goal = params.get("goal");
  if (goal) filter.goal_id = goal;

  for (const key of [
    "due_after",
    "due_before",
    "scheduled_after",
    "scheduled_before",
    "created_after",
    "created_before",
  ] as const) {
    const value = params.get(key);
    if (value) filter[key] = value;
  }

  if (params.get("unscheduled") === "true") filter.unscheduled = true;

  const recurring = params.get("recurring");
  if (recurring === "true") filter.recurring = true;
  else if (recurring === "false") filter.recurring = false;

  const search = params.get("q") ?? "";
  const q = search.trim();
  if (q) filter.q = q;

  return { filter, view, search };
}

/**
 * Apply one manual filter edit to a params set. Falsy values (and a `null`
 * patch entry) delete their param; the `Unscheduled` sentinel writes the flag
 * instead of a scheduled window and retires any window the user had set.
 *
 * Legacy `due`/`scheduled` params are deliberately left alone here: a manual
 * edit only touches the control it came from, while `Clear all` and a parsed
 * sentence sweep the legacy keys.
 */
export function writeTaskFilterParams(
  params: URLSearchParams,
  patch: TaskFilterParamPatch,
): void {
  if (SCHEDULED_KEYS.some((key) => key in patch)) {
    for (const key of SCHEDULED_KEYS) {
      params.delete(FILTER_PARAM_BY_KEY[key]);
    }
  }

  const unscheduled = patch.scheduled_after === UNSCHEDULED_PRESET;
  if (unscheduled) params.set("unscheduled", "true");

  for (const key of FILTER_KEYS) {
    if (!(key in patch)) continue;
    if (
      unscheduled &&
      (key === "scheduled_after" || key === "scheduled_before")
    ) {
      continue;
    }
    const value = patch[key];
    if (!value) params.delete(FILTER_PARAM_BY_KEY[key]);
    else params.set(FILTER_PARAM_BY_KEY[key], String(value));
  }
}

/**
 * Replace every filter param with a sentence's interpretation. The sentence is
 * the whole predicate, so existing manual filters and both legacy keys are
 * swept first. When the parse says `unscheduled`, its due/scheduled windows are
 * discarded in favour of the flag, matching what the bar can display.
 */
export function applyParsedToParams(
  params: URLSearchParams,
  parsed: ParsedTaskFilter,
): void {
  for (const key of FILTER_PARAM_KEYS) params.delete(key);
  if (parsed.priority != null) params.set("priority", String(parsed.priority));
  if (parsed.life_area) params.set("area", parsed.life_area);
  if (parsed.goal_id) params.set("goal", parsed.goal_id);
  if (parsed.unscheduled) params.set("unscheduled", "true");
  else {
    if (parsed.due_after) params.set("due_after", parsed.due_after);
    if (parsed.due_before) params.set("due_before", parsed.due_before);
    if (parsed.scheduled_after)
      params.set("scheduled_after", parsed.scheduled_after);
    if (parsed.scheduled_before)
      params.set("scheduled_before", parsed.scheduled_before);
  }
  if (parsed.created_after) params.set("created_after", parsed.created_after);
  if (parsed.created_before)
    params.set("created_before", parsed.created_before);
  const q = parsed.query?.trim();
  if (q) params.set("q", q);
}

/**
 * How to read each parsed field as usable narrowing. Mapped over every
 * `ParsedTaskFilter` key except `status`, which the page never applies, so a
 * new field forces a decision here instead of being silently ignored.
 */
export const INTERPRETATION_FIELDS: Record<
  Exclude<keyof ParsedTaskFilter, "status">,
  (filter: ParsedTaskFilter) => boolean
> = {
  priority: (filter) => filter.priority != null,
  life_area: (filter) => Boolean(filter.life_area),
  goal_id: (filter) => Boolean(filter.goal_id),
  due_after: (filter) => Boolean(filter.due_after),
  due_before: (filter) => Boolean(filter.due_before),
  scheduled_after: (filter) => Boolean(filter.scheduled_after),
  scheduled_before: (filter) => Boolean(filter.scheduled_before),
  created_after: (filter) => Boolean(filter.created_after),
  created_before: (filter) => Boolean(filter.created_before),
  unscheduled: (filter) => Boolean(filter.unscheduled),
  query: (filter) => Boolean(filter.query?.trim()),
};

/** Whether a parse produced any usable narrowing at all. */
export function hasInterpretation(filter: ParsedTaskFilter): boolean {
  return Object.values(INTERPRETATION_FIELDS).some((present) =>
    present(filter),
  );
}

/** The removers a chip needs; each one clears exactly what that chip shows. */
export interface TaskFilterChipHandlers {
  clearPriority: () => void;
  clearArea: () => void;
  clearGoal: () => void;
  clearDue: () => void;
  clearScheduled: () => void;
  clearCreatedBefore: () => void;
  clearCreatedAfter: () => void;
  clearSearch: () => void;
}

export interface BuildChipsOptions extends TaskFilterChipHandlers {
  /** The selected goal's name, when it is known. */
  goalName?: string | null;
  /**
   * The raw search text. Passing it makes the search chip track typing
   * immediately instead of waiting for the debounced predicate.
   */
  searchText?: string;
}

/**
 * Build the active-filter chips in the bar's fixed order. `Unscheduled` and a
 * scheduled window share the same remover because the URL can only hold one.
 */
export function buildChips(
  filter: TaskFilter,
  options: BuildChipsOptions,
): TaskFilterChip[] {
  const chips: TaskFilterChip[] = [];
  if (filter.priority)
    chips.push({
      key: "priority",
      label: `Priority: P${filter.priority}`,
      onRemove: options.clearPriority,
    });
  if (filter.life_area)
    chips.push({
      key: "area",
      label: `Life area: ${lifeAreaLabel(filter.life_area)}`,
      onRemove: options.clearArea,
    });
  if (filter.goal_id)
    chips.push({
      key: "goal",
      label: options.goalName ? `Goal: ${options.goalName}` : "Goal",
      onRemove: options.clearGoal,
    });
  if (filter.due_after || filter.due_before)
    chips.push({
      key: "due",
      label: rangeFilterLabel(
        "Due",
        filter.due_after ?? null,
        filter.due_before ?? null,
      ),
      onRemove: options.clearDue,
    });
  if (filter.unscheduled)
    chips.push({
      key: "unscheduled",
      label: "Unscheduled",
      onRemove: options.clearScheduled,
    });
  if (filter.scheduled_after || filter.scheduled_before)
    chips.push({
      key: "scheduled",
      label: rangeFilterLabel(
        "Scheduled",
        filter.scheduled_after ?? null,
        filter.scheduled_before ?? null,
      ),
      onRemove: options.clearScheduled,
    });
  if (filter.created_before)
    chips.push({
      key: "created_before",
      label: `Created before ${formatFilterBound(filter.created_before)}`,
      onRemove: options.clearCreatedBefore,
    });
  if (filter.created_after)
    chips.push({
      key: "created_after",
      label: `Created: ${formatFilterBound(filter.created_after)}`,
      onRemove: options.clearCreatedAfter,
    });
  const search = options.searchText ?? filter.q ?? "";
  if (search.trim())
    chips.push({
      key: "q",
      label: `Search: “${search}”`,
      onRemove: options.clearSearch,
    });
  return chips;
}
