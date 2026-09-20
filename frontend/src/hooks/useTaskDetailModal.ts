import { useEffect, useMemo, useState } from "react";
import {
  completeTask,
  deferTask,
  deleteTask,
  getTaskEvents,
  scheduleTask,
  skipTask,
  startTask,
  updateTask,
} from "../api/tasks";
import { useTasksWorkspace } from "../contexts/TasksWorkspaceContext";
import { reactivateStatus } from "../lib/taskStatus";
import type { TaskEvent, TaskResponse } from "../types/tasks";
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
  async function commitPatch(patch: Partial<TaskResponse>) {
    const before = localTask;
    setLocalTask({ ...localTask, ...patch });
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
    await commitPatch({ [field]: newValue } as Partial<TaskResponse>);
  }

  async function handleDelete() {
    const confirmed = window.confirm(
      `Delete "${localTask.title}"? This can't be undone.`,
    );
    if (!confirmed) return;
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
              updateTask(task.id, { status: reactivateStatus(task) }),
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

  function statusMenuItems(): TaskDetailAction[] {
    switch (task.status) {
      case "scheduled":
        return [
          {
            label: "Mark complete",
            onSelect: () => completeWithFade(),
          },
          { label: "Defer…", onSelect: () => toggleForm("defer") },
          { label: "Skip…", onSelect: () => toggleForm("skip") },
          {
            label: "Move to backlog",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: "confirmed" })),
          },
        ];
      case "in_progress":
        return [
          {
            label: "Back to scheduled",
            onSelect: () =>
              runAndClose(() =>
                updateTask(task.id, { status: reactivateStatus(task) }),
              ),
          },
          { label: "Defer…", onSelect: () => toggleForm("defer") },
          { label: "Skip…", onSelect: () => toggleForm("skip") },
        ];
      case "confirmed":
        return [
          {
            label: "Mark complete",
            onSelect: () => completeWithFade(),
          },
          { label: "Skip…", onSelect: () => toggleForm("skip") },
        ];
      case "done":
        return [
          ...(task.scheduled_date
            ? [
                {
                  label: "Move to in progress",
                  onSelect: (): void => {
                    void runAndClose(() =>
                      updateTask(task.id, { status: "in_progress" }),
                    );
                  },
                },
              ]
            : []),
          {
            label: "Move to scheduled",
            onSelect: () =>
              runAndClose(() =>
                updateTask(task.id, { status: reactivateStatus(task) }),
              ),
          },
        ];
      case "skipped":
        return [
          {
            label: "Move to scheduled",
            onSelect: () =>
              runAndClose(() =>
                updateTask(task.id, { status: reactivateStatus(task) }),
              ),
          },
          {
            label: "Move to backlog",
            onSelect: () =>
              runAndClose(() => updateTask(task.id, { status: "confirmed" })),
          },
        ];
      case "pending_review":
        return [{ label: "Skip…", onSelect: () => toggleForm("skip") }];
      default:
        return [];
    }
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
  };
}
