import { useEffect, useState } from "react";
import { completeTask, deferTask, getTaskEvents, skipTask, startTask } from "../api/tasks";
import type { Task, TaskEvent } from "../types/api";

interface Props {
  task: Task;
  onClose: () => void;
  onUpdate: () => void;
}

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [showDefer, setShowDefer] = useState(false);
  const [showSkip, setShowSkip] = useState(false);

  useEffect(() => {
    getTaskEvents(task.id).then(setEvents);
  }, [task.id]);

  async function handleStart() {
    await startTask(task.id);
    onUpdate();
    onClose();
  }

  async function handleComplete() {
    await completeTask(task.id);
    onUpdate();
    onClose();
  }

  async function handleDefer() {
    await deferTask(task.id, deferDate || undefined, deferReason || undefined);
    onUpdate();
    onClose();
  }

  async function handleSkip() {
    await skipTask(task.id, skipReason || undefined);
    onUpdate();
    onClose();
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
          <button onClick={onClose} className="text-text-dim hover:text-text-primary text-lg">
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
              Status: {task.status}
            </span>
            <div className="flex gap-2 flex-wrap">
              {task.status === "scheduled" && (
                <button onClick={handleStart} className="bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium">
                  Start
                </button>
              )}
              {(task.status === "in_progress" || task.status === "scheduled") && (
                <button onClick={handleComplete} className="bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium">
                  Complete
                </button>
              )}
              {(task.status === "scheduled" || task.status === "in_progress") && (
                <>
                  <button
                    onClick={() => setShowDefer(!showDefer)}
                    className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
                  >
                    Defer
                  </button>
                  <button
                    onClick={() => setShowSkip(!showSkip)}
                    className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
                  >
                    Skip
                  </button>
                </>
              )}
            </div>

            {showDefer && (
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
                <button onClick={handleDefer} className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs">
                  Confirm defer
                </button>
              </div>
            )}

            {showSkip && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="text"
                  value={skipReason}
                  onChange={(e) => setSkipReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button onClick={handleSkip} className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs">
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
              <span className="text-text-primary">{task.scheduled_date ?? "—"}</span>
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
              <p className="text-xs text-text-secondary italic">{task.ai_reasoning}</p>
            </div>
          )}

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
                    {e.reason && (
                      <span className="italic"> — {e.reason}</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
