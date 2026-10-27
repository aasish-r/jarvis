import { useEffect, useMemo, useState } from "react";
import {
  completeTask,
  deferTask,
  deleteTask,
  getTaskEvents,
  scheduleTask,
  skipTask,
  startTask,
  unscheduleTask,
  updateTask,
  updateTaskSeries,
} from "../api/tasks";
import { useTasksWorkspace } from "../contexts/TasksWorkspaceContext";
import { todayLocalIso } from "../lib/dates";
import {
  defaultRecurrence,
  isQuotaRule,
  recurrenceEditorInput,
  taskRepeatPayload,
  validateRecurrence,
} from "../lib/recurrence";
import { reactivateMove, taskStatusMenuMoves } from "../lib/taskStatus";
import type { RecurrenceInput } from "../types/recurrence";
import type {
  BoardStatus,
  TaskEvent,
  TaskResponse,
  TaskUpdate,
} from "../types/tasks";
import { useGoals } from "./useGoals";

type OpenForm = "defer" | "skip" | "schedule" | null;

export type TaskDetailEditField =
  | "title"
  | "priority"
  | "estimate"
  | "due_date"
  | "scheduled_date"
  | "scheduled_time"
  | "goal_id"
  | null;

export interface TaskDetailAction {
  label: string;
  onSelect: () => void;
}

interface UseTaskDetailModalArgs {
  task: TaskResponse;
  onClose: () => void;
  onUpdate: () => void;
}

/**
 * The status/click-to-edit state machine behind TaskDetailModal. Owns the
 * optimistic local task snapshot, the mutation helpers and the status-derived
 * primary action and menu so the component only renders.
 */
export function useTaskDetailModal({
  task,
  onClose,
  onUpdate,
}: UseTaskDetailModalArgs) {
  const { flashCompleting } = useTasksWorkspace();
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [openForm, setOpenForm] = useState<OpenForm>(null);
  const [scheduleDate, setScheduleDate] = useState("");

  // Click-to-edit state: only one field at a time, plus a localTask snapshot
  // for optimistic updates and a save-error message for rollback feedback.
  const [editingField, setEditingField] = useState<TaskDetailEditField>(null);
  const [localTask, setLocalTask] = useState<TaskResponse>(task);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  // The repeat editor. Only an open occurrence may change the series rule:
  // "from now" is the only meaning this model has, and a resolved row's edit
  // changes that history only, so it is not offered the series write.
  const [repeatOpen, setRepeatOpen] = useState(false);
  const [repeatDraft, setRepeatDraft] = useState<RecurrenceInput>(() =>
    defaultRecurrence(),
  );
  const [repeatError, setRepeatError] = useState<string | null>(null);
  const [repeatSaving, setRepeatSaving] = useState(false);
  // Reset local edit state when the parent swaps to a different task
  // (modal reused). Resetting during render is the canonical React pattern
  // for "derive state from prop change" without a useEffect-driven sync.
  const [trackedTaskId, setTrackedTaskId] = useState(task.id);
  if (trackedTaskId !== task.id) {
    setTrackedTaskId(task.id);
    setLocalTask(task);
    setEditingField(null);
    setSaveError(null);
    setLifeAreaTouched(false);
    setRepeatOpen(false);
    setRepeatError(null);
  }

  const { data: goalList = [] } = useGoals();
  const activeGoals = useMemo(
    () => goalList.filter((g) => g.status !== "completed"),
    [goalList],
  );

  useEffect(() => {
    getTaskEvents(task.id).then(setEvents);
  }, [task.id]);

  function toggleForm(form: OpenForm) {
    setOpenForm((prev) => (prev === form ? null : form));
  }

  async function runAndClose(fn: () => Promise<unknown>) {
    await fn();
    onUpdate();
    onClose();
  }

  // Phase 6 Plan 03 / UI-SPEC I-03 / D-06: signal the source-column board
  // card to fade out for 200ms before the data refetch removes it. Safe
  // no-op when TaskBoard isn't mounted (e.g. Week view).
  function completeWithFade() {
    flashCompleting(task.id);
    return runAndClose(() => completeTask(task.id));
  }

  // Optimistic update for click-to-edit fields. On success, parent refetches
  // via onUpdate(); on failure, revert localTask and surface an inline alert.
  async function commitPatch(patch: TaskUpdate) {
    const before = localTask;
    // The optimistic snapshot only carries task fields; a repeat write has its
    // own path below because it changes the series, not just this row.
    setLocalTask({ ...localTask, ...patch } as TaskResponse);
    setEditingField(null);
    setSaveError(null);
    try {
      await updateTask(task.id, patch);
      onUpdate();
    } catch {
      setLocalTask(before);
      setSaveError("Could not save changes. Please try again.");
    }
  }

  async function commitField<K extends keyof TaskResponse>(
    field: K,
    newValue: TaskResponse[K],
  ) {
    await commitPatch({ [field]: newValue } as TaskUpdate);
  }

  // A quota has no occurrence row to address, so its rule/target edits and its
  // stop go through the series-addressed write; every resolved row of a
  // date-set series is history and keeps today's read-only behaviour.
  const quotaRepeat = isQuotaRule(localTask.repeat);
  const canEditRepeat =
    localTask.repeat != null &&
    (quotaRepeat
      ? localTask.series_id != null
      : localTask.status !== "done" && localTask.status !== "skipped");
  const repeatStartDate =
    localTask.repeat?.start_date ?? localTask.scheduled_date ?? todayLocalIso();

  function openRepeatEditor() {
    if (!localTask.repeat) return;
    setRepeatDraft(recurrenceEditorInput(localTask.repeat));
    setRepeatError(null);
    setRepeatOpen(true);
  }

  function closeRepeatEditor() {
    setRepeatOpen(false);
    setRepeatError(null);
  }

  // A rule edit changes the series from now; already-materialized days keep
  // their own rows. The response is the fresh occurrence, so the local repeat
  // label updates without a guess, and onUpdate() refreshes the list cards.
  async function saveRepeat() {
    const error = validateRecurrence(repeatDraft);
    if (error) {
      setRepeatError(error);
      return;
    }
    setRepeatSaving(true);
    setRepeatError(null);
    try {
      if (quotaRepeat && localTask.series_id) {
        // No occurrence row exists for a quota: the anchor is the address.
        const updated = await updateTaskSeries(
          localTask.series_id,
          taskRepeatPayload(repeatDraft),
        );
        setLocalTask({
          ...localTask,
          series_id: updated.series_id,
          repeat: updated.repeat,
          repeat_label: updated.repeat_label,
        });
      } else {
        const updated = await updateTask(task.id, {
          repeat: taskRepeatPayload(repeatDraft),
        });
        setLocalTask(updated);
      }
      setRepeatOpen(false);
      onUpdate();
    } catch {
      setRepeatError("Could not change the repeat. Try again.");
    } finally {
      setRepeatSaving(false);
    }
  }

  // Removing the repeat stops future days through the ordinary update; the
  // past days already materialized stay ordinary tasks. A quota stops through
  // the series write: there is no row whose patch could carry the rule.
  async function removeRepeat() {
    setRepeatSaving(true);
    setRepeatError(null);
    try {
      if (quotaRepeat && localTask.series_id) {
        const stopped = await updateTaskSeries(localTask.series_id, null);
        setLocalTask({
          ...localTask,
          series_id: stopped.series_id,
          repeat: null,
          repeat_label: null,
        });
      } else {
        const updated = await updateTask(task.id, { repeat: null });
        setLocalTask(updated);
      }
      setRepeatOpen(false);
      onUpdate();
    } catch {
      setRepeatError("Could not stop the repeat. Try again.");
    } finally {
      setRepeatSaving(false);
    }
  }

  // Confirmation is a UI concern: the surface calls useConfirm() first and
  // only invokes this once the user has confirmed.
  async function handleDelete() {
    await runAndClose(() => deleteTask(task.id));
  }

  function primaryAction(): TaskDetailAction | null {
    switch (task.status) {
      case "scheduled":
        return {
          label: "Start",
          onSelect: () => runAndClose(() => startTask(task.id)),
        };
      case "in_progress":
        return { label: "Complete", onSelect: () => completeWithFade() };
      case "confirmed":
        return { label: "Schedule…", onSelect: () => toggleForm("schedule") };
      case "done":
      case "skipped":
        return {
          label: "Reopen",
          onSelect: () =>
            runAndClose(() =>
              updateTask(task.id, { status: reactivateMove(task).to }),
            ),
        };
      case "pending_review":
        return {
          label: "Confirm",
          onSelect: () =>
            runAndClose(() => updateTask(task.id, { status: "confirmed" })),
        };
      default:
        return null;
    }
  }

  // Run one status move through the mechanism its destination implies: complete
  // fades the source board card, skip collects a reason, everything else is a
  // plain status patch. Which destinations are offered comes from taskStatus.
  // "Move to backlog" (`confirmed`) is the existing unschedule write: the
  // backlog predicate is "open and unscheduled" and TODAY is date-based, so a
  // status-only patch would leave the card (and its time) on today's board.
  function selectStatusMove(to: BoardStatus) {
    if (to === "done") return completeWithFade();
    if (to === "skipped") return toggleForm("skip");
    if (to === "confirmed") return runAndClose(() => unscheduleTask(task.id));
    return runAndClose(() => updateTask(task.id, { status: to }));
  }

  function statusMenuItems(): TaskDetailAction[] {
    const status = task.status as BoardStatus;
    const items: TaskDetailAction[] = taskStatusMenuMoves({
      status,
      scheduled_date: task.scheduled_date,
    }).map((move) => ({
      label: move.label,
      onSelect: () => selectStatusMove(move.to),
    }));

    // Defer reschedules in place rather than moving status; it sits after the
    // first move on the two statuses where deferring is offered.
    if (status === "scheduled" || status === "in_progress") {
      items.splice(1, 0, {
        label: "Defer…",
        onSelect: () => toggleForm("defer"),
      });
    }

    return items;
  }

  function submitSchedule() {
    return runAndClose(() => scheduleTask(task.id, scheduleDate));
  }

  function submitDefer() {
    return runAndClose(() =>
      deferTask(task.id, deferDate || undefined, deferReason || undefined),
    );
  }

  function submitSkip() {
    return runAndClose(() => skipTask(task.id, skipReason || undefined));
  }

  function changeGoal(goalId: string | null) {
    const nextLifeArea = goalId ? goalLifeArea : "personal";
    return commitPatch(
      lifeAreaTouched
        ? { goal_id: goalId }
        : { goal_id: goalId, life_area: nextLifeArea },
    );
  }

  function changeLifeArea(lifeArea: "work" | "personal") {
    setLifeAreaTouched(true);
    return commitField("life_area", lifeArea);
  }

  const goalName =
    localTask.goal_id != null
      ? (activeGoals.find((g) => g.id === localTask.goal_id)?.name ?? "—")
      : "—";
  const lifeArea = localTask.life_area ?? "personal";
  const goalLifeArea =
    localTask.goal_id != null
      ? (goalList.find((g) => g.id === localTask.goal_id)?.life_area ??
        "personal")
      : "personal";

  return {
    events,
    deferDate,
    setDeferDate,
    deferReason,
    setDeferReason,
    skipReason,
    setSkipReason,
    openForm,
    scheduleDate,
    setScheduleDate,
    editingField,
    setEditingField,
    localTask,
    saveError,
    activeGoals,
    goalName,
    lifeArea,
    toggleForm,
    commitPatch,
    commitField,
    handleDelete,
    primaryAction,
    statusMenuItems,
    submitSchedule,
    submitDefer,
    submitSkip,
    changeGoal,
    changeLifeArea,
    repeatOpen,
    repeatDraft,
    setRepeatDraft,
    repeatError,
    repeatSaving,
    canEditRepeat,
    repeatStartDate,
    openRepeatEditor,
    closeRepeatEditor,
    saveRepeat,
    removeRepeat,
  };
}
