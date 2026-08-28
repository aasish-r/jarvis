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
import { useGoals } from "../hooks/useGoals";
import { tasksPageStore } from "../stores/tasksPageStore";
import type { Task, TaskEvent } from "../types/api";
import { lifeAreaLabel } from "../lib/lifeArea";
import { ClickToEditField } from "./ClickToEditField";
import { CommentThread } from "./CommentThread";
import { CyclePill, GoalSelectPill, SelectPill } from "./pills";
import { StatusMenu, type StatusMenuItem } from "./StatusMenu";

interface Props {
  task: Task;
  onClose: () => void;
  onUpdate: () => void;
}

// When reopening a terminal task or moving it "back to scheduled", route to
// `scheduled` only if the task has a scheduled_date, otherwise `confirmed`.
// Without this, a task with no date could land in status=scheduled + date=null,
// which is an invalid state not produced by any other code path.
function reactivateStatus(task: Task): "scheduled" | "confirmed" {
  return task.scheduled_date ? "scheduled" : "confirmed";
}

const primaryBtnClass =
  "bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium";

const editInputClass =
  "bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 text-xs text-text-primary outline-none";

type OpenForm = "defer" | "skip" | "schedule" | null;

const PRIORITY_OPTIONS = [1, 2, 3, 4, 5] as const;
const LIFE_AREAS = ["work", "personal"] as const;

type EditField =
  | "title"
  | "priority"
  | "estimate"
  | "due_date"
  | "scheduled_date"
  | "scheduled_time"
  | "goal_id"
  | null;

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [openForm, setOpenForm] = useState<OpenForm>(null);
  const [scheduleDate, setScheduleDate] = useState("");

  // Click-to-edit state: only one field at a time, plus a localTask snapshot
  // for optimistic updates and a save-error message for rollback feedback.
  const [editingField, setEditingField] = useState<EditField>(null);
  const [localTask, setLocalTask] = useState<Task>(task);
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
    tasksPageStore.getSnapshot().flashCompleting?.(task.id);
    return runAndClose(() => completeTask(task.id));
  }

  // Optimistic update for click-to-edit fields. On success, parent refetches
  // via onUpdate(); on failure, revert localTask and surface an inline alert.
  async function commitPatch(patch: Partial<Task>) {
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

  async function commitField<K extends keyof Task>(
    field: K,
    newValue: Task[K],
  ) {
    await commitPatch({ [field]: newValue } as Partial<Task>);
  }

  async function handleDelete() {
    const confirmed = window.confirm(
      `Delete "${localTask.title}"? This can't be undone.`,
    );
    if (!confirmed) return;
    await runAndClose(() => deleteTask(task.id));
  }

  function renderPrimaryButton() {
    switch (task.status) {
      case "scheduled":
        return (
          <button
            onClick={() => runAndClose(() => startTask(task.id))}
            className={primaryBtnClass}
          >
            Start
          </button>
        );
      case "in_progress":
        return (
          <button
            onClick={() => completeWithFade()}
            className={primaryBtnClass}
          >
            Complete
          </button>
        );
      case "confirmed":
        return (
          <button
            onClick={() => toggleForm("schedule")}
            className={primaryBtnClass}
          >
            Schedule…
          </button>
        );
      case "done":
      case "skipped":
        return (
          <button
            onClick={() =>
              runAndClose(() =>
                updateTask(task.id, { status: reactivateStatus(task) }),
              )
            }
            className={primaryBtnClass}
          >
            Reopen
          </button>
        );
      case "pending_review":
        return (
          <button
            onClick={() =>
              runAndClose(() => updateTask(task.id, { status: "confirmed" }))
            }
            className={primaryBtnClass}
          >
            Confirm
          </button>
        );
      default:
        return null;
    }
  }

  function menuItems(): StatusMenuItem[] {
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
                  onSelect: () =>
                    runAndClose(() =>
                      updateTask(task.id, { status: "in_progress" }),
                    ),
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

  return (
    <div
      className="fixed inset-0 bg-black/20 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg w-[480px] max-h-[80vh] overflow-y-auto shadow-lg"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-start p-5 border-b border-border-subtle">
          <div className="flex-1">
            <p className="text-[10px] tracking-wide text-text-dim">#{localTask.reference_number}</p>
            <h2 className="font-serif text-lg font-normal">
              <ClickToEditField<string>
              value={localTask.title}
              active={editingField === "title"}
              onActivate={() => setEditingField("title")}
              onCancel={() => setEditingField(null)}
              onCommit={(v) => commitField("title", v.trim())}
              className="font-serif text-lg font-normal"
              renderDisplay={(v) => <span>{v}</span>}
              renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
                <input
                  ref={inputRef as React.RefObject<HTMLInputElement>}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onBlur={commit}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commit();
                    }
                    if (e.key === "Escape") cancel();
                  }}
                  className="w-full bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 font-serif text-lg text-text-primary outline-none"
                />
              )}
              />
            </h2>
          </div>
          <button
            onClick={onClose}
            className="text-text-dim hover:text-text-primary text-lg"
          >
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
              Status: {task.status}
            </span>
            <div className="flex gap-2 flex-wrap items-center">
              {renderPrimaryButton()}
              <StatusMenu items={menuItems()} />
            </div>

            {openForm === "schedule" && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="date"
                  value={scheduleDate}
                  onChange={(e) => setScheduleDate(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                />
                <button
                  onClick={() =>
                    runAndClose(() => scheduleTask(task.id, scheduleDate))
                  }
                  disabled={!scheduleDate}
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
                >
                  Confirm schedule
                </button>
              </div>
            )}

            {openForm === "defer" && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="date"
                  value={deferDate}
                  onChange={(e) => setDeferDate(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="New date (optional)"
                />
                <input
                  type="text"
                  value={deferReason}
                  onChange={(e) => setDeferReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button
                  onClick={() =>
                    runAndClose(() =>
                      deferTask(
                        task.id,
                        deferDate || undefined,
                        deferReason || undefined,
                      ),
                    )
                  }
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
                >
                  Confirm defer
                </button>
              </div>
            )}

            {openForm === "skip" && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="text"
                  value={skipReason}
                  onChange={(e) => setSkipReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button
                  onClick={() =>
                    runAndClose(() =>
                      skipTask(task.id, skipReason || undefined),
                    )
                  }
                  className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
                >
                  Confirm skip
                </button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <span className="text-text-dim block mb-1">Priority</span>
              <ClickToEditField<number>
                value={localTask.priority}
                active={editingField === "priority"}
                onActivate={() => setEditingField("priority")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("priority", v)}
                className="text-text-primary"
                renderDisplay={(v) => (
                  <span aria-label="Edit priority">P{v}</span>
                )}
                renderEdit={({ draft, setDraft }) => (
                  <CyclePill
                    value={draft}
                    options={PRIORITY_OPTIONS}
                    format={(v) => `P${v}`}
                    onChange={(v) => {
                      setDraft(v);
                      void commitField("priority", v);
                    }}
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Estimate</span>
              <ClickToEditField<number | null>
                value={localTask.estimated_minutes}
                active={editingField === "estimate"}
                onActivate={() => setEditingField("estimate")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("estimated_minutes", v)}
                className="text-text-primary"
                renderDisplay={(v) => (
                  <span aria-label="Edit estimate">{v ? `~${v}m` : "—"}</span>
                )}
                renderEdit={({ inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    placeholder="min"
                    inputMode="numeric"
                    defaultValue={localTask.estimated_minutes ?? ""}
                    onChange={(e) => {
                      e.target.value = e.target.value.replace(/\D/g, "");
                    }}
                    onBlur={(e) => {
                      const n = parseInt(e.target.value, 10);
                      void commitField("estimated_minutes", n > 0 ? n : null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commit();
                      if (e.key === "Escape") cancel();
                    }}
                    className="w-[60px] px-2 py-0.5 rounded-lg text-[10px] border border-border-focus bg-bg-page text-text-primary outline-none"
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Effort</span>
              <span className="text-text-primary">
                {localTask.effort_level && localTask.effort_category
                  ? `${localTask.effort_level} · ${localTask.effort_category}`
                  : "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Due date</span>
              <ClickToEditField<string | null>
                value={localTask.due_date}
                active={editingField === "due_date"}
                onActivate={() => setEditingField("due_date")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("due_date", v)}
                className="text-text-primary"
                renderDisplay={(v) => (
                  <span aria-label="Edit due date">{v ?? "—"}</span>
                )}
                renderEdit={({ inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Due date input"
                    type="date"
                    defaultValue={localTask.due_date ?? ""}
                    onBlur={(e) => {
                      void commitField("due_date", e.target.value || null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commit();
                      if (e.key === "Escape") cancel();
                    }}
                    className={editInputClass}
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Scheduled date</span>
              <ClickToEditField<string | null>
                value={localTask.scheduled_date}
                active={editingField === "scheduled_date"}
                onActivate={() => setEditingField("scheduled_date")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("scheduled_date", v)}
                className="text-text-primary"
                renderDisplay={(v) => (
                  <span aria-label="Edit scheduled date">{v ?? "—"}</span>
                )}
                renderEdit={({ inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Scheduled date input"
                    type="date"
                    defaultValue={localTask.scheduled_date ?? ""}
                    onBlur={(e) => {
                      void commitField(
                        "scheduled_date",
                        e.target.value || null,
                      );
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commit();
                      if (e.key === "Escape") cancel();
                    }}
                    className={editInputClass}
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Scheduled time</span>
              <ClickToEditField<string | null>
                value={localTask.scheduled_time}
                active={editingField === "scheduled_time"}
                onActivate={() => setEditingField("scheduled_time")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("scheduled_time", v)}
                className="text-text-primary"
                renderDisplay={(v) => (
                  <span aria-label="Edit scheduled time">{v ?? "—"}</span>
                )}
                renderEdit={({ inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Scheduled time input"
                    type="time"
                    defaultValue={localTask.scheduled_time ?? ""}
                    onBlur={(e) => {
                      void commitField(
                        "scheduled_time",
                        e.target.value || null,
                      );
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commit();
                      if (e.key === "Escape") cancel();
                    }}
                    className={editInputClass}
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Goal</span>
              <ClickToEditField<string | null>
                value={localTask.goal_id}
                active={editingField === "goal_id"}
                onActivate={() => setEditingField("goal_id")}
                onCancel={() => setEditingField(null)}
                onCommit={(v) => commitField("goal_id", v)}
                className="text-text-primary"
                renderDisplay={() => (
                  <span aria-label="Edit goal">{goalName}</span>
                )}
                renderEdit={({ draft, setDraft }) => (
                  <GoalSelectPill
                    goals={activeGoals}
                    value={draft}
                    onChange={(v) => {
                      setDraft(v);
                      const nextLifeArea = v ? goalLifeArea : "personal";
                      void commitPatch(
                        lifeAreaTouched
                          ? { goal_id: v }
                          : { goal_id: v, life_area: nextLifeArea },
                      );
                    }}
                    placeholder="No goal"
                  />
                )}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Life area</span>
              <SelectPill
                value={lifeArea}
                options={LIFE_AREAS}
                format={lifeAreaLabel}
                onChange={(v) => {
                  setLifeAreaTouched(true);
                  void commitField("life_area", v);
                }}
              />
            </div>
            <div>
              <span className="text-text-dim block mb-1">Deferred</span>
              <span className="text-text-primary">
                {localTask.deferred_count}×
              </span>
            </div>
          </div>

          {saveError && (
            <p role="alert" className="text-[11px] text-accent-red mt-2">
              {saveError}
            </p>
          )}

          {localTask.ai_reasoning && (
            <div>
              <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-1">
                AI Reasoning
              </span>
              <p className="text-xs text-text-secondary italic">
                {localTask.ai_reasoning}
              </p>
            </div>
          )}

          <div className="border-t pt-3 mt-3">
            <h3 className="text-xs font-semibold text-gray-500 uppercase mb-2">
              Comments
            </h3>
            <CommentThread taskId={task.id} />
          </div>

          {events.length > 0 && (
            <div>
              <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
                History
              </span>
              <div className="space-y-1.5">
                {events.map((e) => (
                  <div key={e.id} className="text-[11px] text-text-muted">
                    <span className="text-text-dim">
                      {new Date(e.created_at).toLocaleDateString()}
                    </span>{" "}
                    {e.from_status} → {e.to_status}
                    {e.reason && <span className="italic"> — {e.reason}</span>}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="border-t border-border-subtle pt-3 mt-3 flex justify-end">
            <button
              onClick={handleDelete}
              className="text-[11px] text-accent-red hover:underline"
            >
              Delete task
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
