import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
  type RefObject,
} from "react";
import {
  addMinutesToTime,
  buildDateTime,
  compareTimes,
  localDate,
  normalizeSlotTitle,
  timePart,
} from "../lib/plannerSlots";
import { recurrenceEquals, validateRecurrence } from "../lib/recurrence";
import { isRunning } from "../lib/slotStatus";
import type { LifeArea } from "../types/api";
import type {
  RecurrenceInput,
  RecurrenceScope,
  SlotCreateRequest,
  SlotUpdateRequest,
  TaskSummaryOut,
  TimeBlockOut,
} from "../types/planner";

export type BlockTypeValue = TimeBlockOut["block_type"];

export interface BlockTypeOption {
  value: BlockTypeValue;
  label: string;
}

export const LIFE_AREAS: LifeArea[] = ["work", "personal"];

export const BLOCK_TYPES: BlockTypeOption[] = [
  { value: "focus", label: "Focus" },
  { value: "meeting", label: "Meeting" },
];

export function datePartFromDateTime(startsAt: string): string {
  return localDate(startsAt) ?? new Date().toISOString().slice(0, 10);
}

function defaultEndTime(startsAt: string, endsAt: string | null): string {
  const start = timePart(startsAt);
  const end = timePart(endsAt ?? startsAt);
  return compareTimes(start, end) >= 0 ? addMinutesToTime(start, 1) : end;
}

function sameTaskIds(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const left = [...a].sort();
  const right = [...b].sort();
  return left.every((id, index) => id === right[index]);
}

interface SlotMetadataValues {
  title: string;
  startTime: string;
  endTime: string;
  blockType: BlockTypeValue;
  lifeArea: LifeArea;
  goalId: string | null;
  recurrence: RecurrenceInput | null;
}

/** Whether the editor's non-task fields still match the saved occurrence. */
function sameSlotMetadata(
  block: TimeBlockOut,
  values: SlotMetadataValues,
): boolean {
  return (
    values.title === normalizeSlotTitle(block.title) &&
    values.startTime === timePart(block.starts_at) &&
    values.endTime === defaultEndTime(block.starts_at, block.ends_at) &&
    values.blockType === block.block_type &&
    values.lifeArea === (block.life_area ?? "personal") &&
    values.goalId === (block.goal?.id ?? null) &&
    recurrenceEquals(values.recurrence, block.recurrence ?? null)
  );
}

interface EditorAnchor {
  top: number;
  bottom?: number;
  left: number;
  width: number;
}

export function computeEditorPosition(
  contentRect: DOMRect,
  anchorRect: EditorAnchor,
  viewportHeight: number,
): CSSProperties | null {
  if (contentRect.height === 0) return null; // Skip in JSDOM / hidden state

  const anchorBottom =
    anchorRect.bottom !== undefined ? anchorRect.bottom : anchorRect.top + 48;
  const defaultTop = anchorBottom + 4;
  const spaceBelow = viewportHeight - defaultTop;
  const defaultMaxHeightBelow = spaceBelow - 16;
  const spaceAbove = anchorRect.top - 16;

  if (contentRect.height > spaceBelow && spaceAbove > spaceBelow) {
    return {
      bottom: viewportHeight - anchorRect.top + 4,
      left: anchorRect.left,
      width: Math.max(anchorRect.width, 260),
      maxHeight: `${spaceAbove}px`,
      zIndex: 9999,
    };
  }
  return {
    top: defaultTop,
    left: anchorRect.left,
    width: Math.max(anchorRect.width, 260),
    maxHeight: `${defaultMaxHeightBelow}px`,
    zIndex: 9999,
  };
}

export function computePopoverPosition(
  contentRect: DOMRect,
  hostRect: DOMRect | null,
  viewportHeight: number,
): CSSProperties {
  if (contentRect.bottom > viewportHeight - 16) {
    return {
      bottom: 0,
      left: 60,
      width: 280,
      maxHeight: hostRect ? `${hostRect.bottom - 16}px` : "calc(100vh - 32px)",
      overflowY: "auto",
    };
  }
  return {
    top: 0,
    left: 60,
    width: 280,
    maxHeight: hostRect
      ? `${viewportHeight - hostRect.top - 16}px`
      : "calc(100vh - 32px)",
    overflowY: "auto",
  };
}

/**
 * Owns the viewport-clamp layout effect shared by the slot editor and the
 * create popover. The caller supplies the initial style and a memoized pure
 * function that maps the measured content/host rects to a style (or `null` to
 * keep the initial style). `compute` must be memoized (e.g. `useCallback`) so
 * the effect only re-runs when the caller's anchor data changes.
 */
export function useViewportClamp<T extends HTMLElement>(
  initialStyle: CSSProperties,
  compute: (
    contentRect: DOMRect,
    hostRect: DOMRect | null,
  ) => CSSProperties | null,
): { ref: RefObject<T | null>; style: CSSProperties } {
  const ref = useRef<T | null>(null);
  const [style, setStyle] = useState<CSSProperties>(initialStyle);

  useLayoutEffect(() => {
    if (!ref.current) return;
    const contentRect = ref.current.getBoundingClientRect();
    const hostRect = ref.current.parentElement?.getBoundingClientRect() ?? null;
    const next = compute(contentRect, hostRect);
    if (next) setStyle(next);
  }, [compute]);

  return { ref, style };
}

export interface UseSlotFormOptions {
  mode: "create" | "edit";
  tasks: TaskSummaryOut[];
  block?: TimeBlockOut;
  selectedDate?: string;
  initialStartTime?: string;
  initialEndTime?: string;
  onCreate?: (data: SlotCreateRequest) => void | Promise<void>;
  onUpdate?: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  /**
   * Present when the host must ask "this / following / all" before writing to a
   * series occurrence. Resolves to the chosen scope, or `null` when cancelled.
   */
  requestScope?: () => Promise<RecurrenceScope | null>;
  onClose: () => void;
}

export interface SlotForm {
  title: string;
  startTime: string;
  endTime: string;
  blockType: BlockTypeValue;
  lifeArea: LifeArea;
  selectedTaskIds: string[];
  selectedGoalId: string | null;
  recurrence: RecurrenceInput | null;
  /**
   * Whether the task picker may be used. Recurring *occurrences* hold tasks;
   * a brand-new repeat is created content-free and gets its content afterwards.
   */
  canLinkTasks: boolean;
  /**
   * An `in_progress` focus session: the editor is content-only, so Save writes
   * just the task set. The session's clock belongs to Finish, and the server
   * keeps its title/life area rather than deriving them from the tasks.
   */
  isRunningSession: boolean;
  /** The date the slot belongs to (`YYYY-MM-DD`), used to seed a repeat rule. */
  slotDate: string;
  error: string | null;
  tasksById: Map<string, TaskSummaryOut>;
  pickerTasks: TaskSummaryOut[];
  selectedTasks: TaskSummaryOut[];
  derivedEffortCategory: string | null;
  selectedLifeAreas: Set<LifeArea>;
  hasMixedLinkedLifeAreas: boolean;
  resolvedLifeArea: LifeArea;
  autoDerivedGoalId: string | null;
  isGoalReadOnly: boolean;
  effectiveGoalId: string | null;
  setTitle: (value: string) => void;
  setStartTime: (value: string) => void;
  setEndTime: (value: string) => void;
  setBlockType: (value: BlockTypeValue) => void;
  selectLifeArea: (area: LifeArea) => void;
  setSelectedTaskIds: (ids: string[]) => void;
  setSelectedGoalId: (id: string | null) => void;
  setRecurrence: (rule: RecurrenceInput | null) => void;
  handleSubmit: (event: FormEvent) => void | Promise<void>;
}

export function useSlotForm({
  mode,
  tasks,
  block,
  selectedDate,
  initialStartTime,
  initialEndTime,
  onCreate,
  onUpdate,
  requestScope,
  onClose,
}: UseSlotFormOptions): SlotForm {
  const isCreate = mode === "create";
  const datePart = block ? datePartFromDateTime(block.starts_at) : null;
  const slotDate = datePart ?? selectedDate ?? "";

  const [title, setTitleState] = useState(() => block?.title ?? "");
  const [startTime, setStartTimeState] = useState(() =>
    block ? timePart(block.starts_at) : (initialStartTime ?? ""),
  );
  const [endTime, setEndTimeState] = useState(() =>
    block
      ? defaultEndTime(block.starts_at, block.ends_at)
      : (initialEndTime ?? ""),
  );
  const [blockType, setBlockType] = useState<BlockTypeValue>(
    () => block?.block_type ?? "focus",
  );
  const [lifeArea, setLifeArea] = useState<LifeArea>(
    () => block?.life_area ?? "personal",
  );
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>(() =>
    block ? block.tasks.map((task) => task.id) : [],
  );
  const [selectedGoalId, setSelectedGoalId] = useState<string | null>(
    () => block?.goal?.id ?? null,
  );
  const [recurrence, setRecurrenceState] = useState<RecurrenceInput | null>(
    () => block?.recurrence ?? null,
  );
  const [error, setError] = useState<string | null>(null);

  const setRecurrence = useCallback(
    (rule: RecurrenceInput | null) => {
      setRecurrenceState(rule);
      // A brand-new repeat is created content-free; its tasks are attached to
      // individual occurrences after the repeat exists.
      if (rule && isCreate) setSelectedTaskIds([]);
      setError(null);
    },
    [isCreate],
  );

  const setTitle = useCallback((value: string) => {
    setTitleState(value);
    setError(null);
  }, []);
  const setStartTime = useCallback((value: string) => {
    setStartTimeState(value);
    setError(null);
  }, []);
  const setEndTime = useCallback((value: string) => {
    setEndTimeState(value);
    setError(null);
  }, []);
  const selectLifeArea = useCallback((area: LifeArea) => {
    setLifeArea(area);
    setLifeAreaTouched(true);
  }, []);

  const tasksById = useMemo(() => {
    const map = new Map<string, TaskSummaryOut>();
    tasks.forEach((task) => map.set(task.id, task));
    block?.tasks.forEach((task) => {
      if (!map.has(task.id)) map.set(task.id, task);
    });
    return map;
  }, [tasks, block]);

  const pickerTasks = useMemo(
    () => Array.from(tasksById.values()),
    [tasksById],
  );

  const selectedTasks = useMemo(
    () =>
      selectedTaskIds
        .map((id) => tasksById.get(id))
        .filter((task): task is TaskSummaryOut => Boolean(task)),
    [selectedTaskIds, tasksById],
  );

  const derivedEffortCategory = useMemo(() => {
    // Create mode keeps the task-list order of the original popover; edit mode
    // follows selection order (the order the chips are shown in).
    const ordered = isCreate
      ? tasks.filter((task) => selectedTaskIds.includes(task.id))
      : selectedTasks;
    for (const task of ordered) {
      if (task.effort_category) return task.effort_category;
    }
    return null;
  }, [isCreate, tasks, selectedTaskIds, selectedTasks]);

  const selectedLifeAreas = useMemo(() => {
    const areas = selectedTasks
      .map((task) => task.life_area ?? (isCreate ? "personal" : undefined))
      .filter((area): area is LifeArea => Boolean(area));
    return new Set(areas);
  }, [selectedTasks, isCreate]);

  const hasMixedLinkedLifeAreas = selectedLifeAreas.size > 1;
  const resolvedLifeArea: LifeArea =
    lifeAreaTouched || selectedLifeAreas.size !== 1
      ? lifeArea
      : (Array.from(selectedLifeAreas)[0] as LifeArea);

  const autoDerivedGoalId = useMemo(() => {
    const goalsFromTasks = selectedTasks
      .map((task) => task.goal_id)
      .filter((goalId): goalId is string => goalId !== null);
    if (goalsFromTasks.length > 0 && new Set(goalsFromTasks).size === 1) {
      return goalsFromTasks[0];
    }
    return null;
  }, [selectedTasks]);
  const isGoalReadOnly =
    selectedTaskIds.length > 0 && autoDerivedGoalId !== null;
  const effectiveGoalId = isGoalReadOnly ? autoDerivedGoalId : selectedGoalId;

  const canLinkTasks = isCreate ? recurrence === null : true;
  const isRunningSession = !isCreate && block != null && isRunning(block);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isRunningSession && block) {
      try {
        await onUpdate?.(block.id, { task_ids: selectedTaskIds });
        onClose();
      } catch {
        setError("Couldn't link tasks. Try again.");
      }
      return;
    }
    const normalizedTitle = normalizeSlotTitle(title);
    if (!normalizedTitle) {
      setError("Name this slot before saving.");
      return;
    }
    if (compareTimes(startTime, endTime) >= 0) {
      setError("End time must be after start time.");
      return;
    }

    if (block && datePart) {
      try {
        const taskIdsChanged = !sameTaskIds(
          selectedTaskIds,
          block.tasks.map((task) => task.id),
        );
        // A series *occurrence* can hold its own tasks. When only its content
        // changed, save through the plain slot update: a series edit would ask
        // for a scope the user did not mean and could detach the occurrence.
        //
        // The goal the write will actually use is the effective one: an
        // occurrence whose goal is derived from its tasks has not had a goal
        // edit just because the derived goal moved with the task change. The
        // read-only picker therefore compares against its untouched baseline,
        // while a user-chosen goal compares as the effective goal.
        const goalIdForComparison = isGoalReadOnly
          ? (block.goal?.id ?? null)
          : effectiveGoalId;
        const taskContentOnlyEdit =
          Boolean(block.series_id) &&
          taskIdsChanged &&
          sameSlotMetadata(block, {
            title: normalizedTitle,
            startTime,
            endTime,
            blockType,
            lifeArea,
            goalId: goalIdForComparison,
            recurrence,
          });

        if (taskContentOnlyEdit) {
          await onUpdate?.(block.id, {
            title: normalizedTitle,
            task_ids: selectedTaskIds,
          });
          onClose();
          return;
        }

        let scope: RecurrenceScope | undefined;
        if (block.series_id && requestScope) {
          const chosen = await requestScope();
          if (chosen === null) return; // cancelled — keep the editor open
          scope = chosen;
        }
        const payload: SlotUpdateRequest = {
          title: normalizedTitle,
          starts_at: buildDateTime(datePart, startTime),
          ends_at: buildDateTime(datePart, endTime),
          block_type: blockType,
          life_area: resolvedLifeArea,
          goal_id: effectiveGoalId,
          effort_category:
            derivedEffortCategory as SlotUpdateRequest["effort_category"],
        };
        // Leave the occurrence's attached work alone unless it changed: a
        // series edit must not silently unlink the tasks on this occurrence.
        if (taskIdsChanged || !recurrence) {
          payload.task_ids = selectedTaskIds;
        }
        if (recurrence) {
          payload.recurrence = recurrence;
        } else if (block.recurrence) {
          payload.clear_recurrence = true;
        }
        if (scope) {
          payload.scope = scope;
          payload.occurrence_date = datePart;
        }
        await onUpdate?.(block.id, payload);
        onClose();
      } catch {
        setError("Couldn't save slot. Try again.");
      }
      return;
    }

    if (recurrence) {
      const recurrenceError = validateRecurrence(recurrence);
      if (recurrenceError) {
        setError(recurrenceError);
        return;
      }
    }

    onCreate?.({
      title: normalizedTitle,
      block_type: blockType,
      source: "manual",
      starts_at: buildDateTime(selectedDate ?? "", startTime),
      ends_at: buildDateTime(selectedDate ?? "", endTime),
      life_area: resolvedLifeArea,
      task_ids: recurrence ? [] : selectedTaskIds,
      goal_id: effectiveGoalId,
      effort_category:
        derivedEffortCategory as SlotCreateRequest["effort_category"],
      ...(recurrence ? { recurrence } : {}),
    });
    onClose();
  };

  return {
    title,
    startTime,
    endTime,
    blockType,
    lifeArea,
    selectedTaskIds,
    selectedGoalId,
    recurrence,
    canLinkTasks,
    isRunningSession,
    slotDate,
    error,
    tasksById,
    pickerTasks,
    selectedTasks,
    derivedEffortCategory,
    selectedLifeAreas,
    hasMixedLinkedLifeAreas,
    resolvedLifeArea,
    autoDerivedGoalId,
    isGoalReadOnly,
    effectiveGoalId,
    setTitle,
    setStartTime,
    setEndTime,
    setBlockType,
    selectLifeArea,
    setSelectedTaskIds,
    setSelectedGoalId,
    setRecurrence,
    handleSubmit,
  };
}
