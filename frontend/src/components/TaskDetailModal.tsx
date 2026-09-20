import type { TaskResponse } from "../types/tasks";
import { lifeAreaLabel } from "../lib/lifeArea";
import { useTaskDetailModal } from "../hooks/useTaskDetailModal";
import { ClickToEditField } from "./ClickToEditField";
import { CommentThread } from "./CommentThread";
import { CyclePill, GoalSelectPill, SelectPill } from "./pills";
import { StatusMenu } from "./StatusMenu";

interface Props {
  task: TaskResponse;
  onClose: () => void;
  onUpdate: () => void;
}

const primaryBtnClass =
  "bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium";

const editInputClass =
  "bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 text-xs text-text-primary outline-none";

const PRIORITY_OPTIONS = [1, 2, 3, 4, 5] as const;
const LIFE_AREAS = ["work", "personal"] as const;

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const {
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
    commitField,
    handleDelete,
    primaryAction,
    statusMenuItems,
    submitSchedule,
    submitDefer,
    submitSkip,
    changeGoal,
    changeLifeArea,
  } = useTaskDetailModal({ task, onClose, onUpdate });

  const primary = primaryAction();

  return (
    <div
      className="fixed inset-0 bg-black/20 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg w-[480px] max-h-[80vh] overflow-y-auto shadow-floating"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-start p-5 border-b border-border-subtle">
          <div className="flex-1">
            <p className="text-tiny tracking-wide text-text-dim">#{localTask.reference_number}</p>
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
            <span className="text-tiny uppercase tracking-wider text-text-dim block mb-2">
              Status: {task.status}
            </span>
            <div className="flex gap-2 flex-wrap items-center">
              {primary ? (
                <button
                  onClick={() => void primary.onSelect()}
                  className={primaryBtnClass}
                >
                  {primary.label}
                </button>
              ) : null}
              <StatusMenu items={statusMenuItems()} />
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
                  onClick={() => void submitSchedule()}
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
                  onClick={() => void submitDefer()}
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
                  onClick={() => void submitSkip()}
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
                renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    placeholder="min"
                    inputMode="numeric"
                    value={draft ?? ""}
                    onChange={(e) => {
                      const digits = e.target.value.replace(/\D/g, "");
                      const n = parseInt(digits, 10);
                      setDraft(Number.isFinite(n) && n > 0 ? n : null);
                    }}
                    onBlur={commit}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commit();
                      if (e.key === "Escape") cancel();
                    }}
                    className="w-[60px] px-2 py-0.5 rounded-lg text-tiny border border-border-focus bg-bg-page text-text-primary outline-none"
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
                renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Due date input"
                    type="date"
                    value={draft ?? ""}
                    onChange={(e) => setDraft(e.target.value || null)}
                    onBlur={commit}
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
                renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Scheduled date input"
                    type="date"
                    value={draft ?? ""}
                    onChange={(e) => setDraft(e.target.value || null)}
                    onBlur={commit}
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
                renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
                  <input
                    ref={inputRef as React.RefObject<HTMLInputElement>}
                    aria-label="Scheduled time input"
                    type="time"
                    value={draft ?? ""}
                    onChange={(e) => setDraft(e.target.value || null)}
                    onBlur={commit}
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
                      void changeGoal(v);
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
                  void changeLifeArea(v);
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
            <p role="alert" className="text-label text-accent-red mt-2">
              {saveError}
            </p>
          )}

          {localTask.ai_reasoning && (
            <div>
              <span className="text-tiny uppercase tracking-wider text-text-dim block mb-1">
                AI Reasoning
              </span>
              <p className="text-xs text-text-secondary italic">
                {localTask.ai_reasoning}
              </p>
            </div>
          )}

          <div className="border-t pt-3 mt-3">
            <h3 className="text-xs font-semibold text-text-muted uppercase mb-2">
              Comments
            </h3>
            <CommentThread taskId={task.id} />
          </div>

          {events.length > 0 && (
            <div>
              <span className="text-tiny uppercase tracking-wider text-text-dim block mb-2">
                History
              </span>
              <div className="space-y-1.5">
                {events.map((e) => (
                  <div key={e.id} className="text-label text-text-muted">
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
              className="text-label text-accent-red hover:underline"
            >
              Delete task
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
