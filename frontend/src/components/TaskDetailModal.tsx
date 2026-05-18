import { useEffect, useState } from "react";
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
import type { Task, TaskEvent } from "../types/api";
import { CommentThread } from "./CommentThread";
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

type OpenForm = "defer" | "skip" | "schedule" | null;

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [openForm, setOpenForm] = useState<OpenForm>(null);
  const [scheduleDate, setScheduleDate] = useState("");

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

  async function handleDelete() {
    const confirmed = window.confirm(
      `Delete "${task.title}"? This can't be undone.`,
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
            onClick={() => runAndClose(() => completeTask(task.id))}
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
            onSelect: () => runAndClose(() => completeTask(task.id)),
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
            onSelect: () => runAndClose(() => completeTask(task.id)),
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
          <h2 className="font-serif text-lg font-normal">{task.title}</h2>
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
              <span className="text-text-primary">P{task.priority}</span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Estimate</span>
              <span className="text-text-primary">
                {task.estimated_minutes ? `~${task.estimated_minutes}m` : "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Effort</span>
              <span className="text-text-primary">
                {task.effort_level && task.effort_category
                  ? `${task.effort_level} · ${task.effort_category}`
                  : "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Due date</span>
              <span className="text-text-primary">{task.due_date ?? "—"}</span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Scheduled</span>
              <span className="text-text-primary">
                {task.scheduled_date ?? "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Deferred</span>
              <span className="text-text-primary">{task.deferred_count}×</span>
            </div>
          </div>

          {task.ai_reasoning && (
            <div>
              <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-1">
                AI Reasoning
              </span>
              <p className="text-xs text-text-secondary italic">
                {task.ai_reasoning}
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
