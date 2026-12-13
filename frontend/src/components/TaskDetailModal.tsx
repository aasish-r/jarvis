import { restoreTask } from "../api/tasks";
import type { TaskResponse } from "../types/tasks";
import { lifeAreaLabel } from "../lib/lifeArea";
import { isQuotaRule, repeatDisplayLabel } from "../lib/recurrence";
import { MISSED_DETAIL_LABEL } from "../lib/taskPresentation";
import { useTaskDetailModal } from "../hooks/useTaskDetailModal";
import {
  Button,
  InlineInput,
  Input,
  Modal,
  SectionLabel,
  Text,
  useToast,
} from "../ui";
import { ClickToEditField } from "./ClickToEditField";
import { CommentThread } from "./CommentThread";
import { CyclePill, GoalSelectPill, SelectPill } from "./pills";
import { RepeatEditor } from "./RepeatEditor";
import { StatusMenu } from "./StatusMenu";
import { TaskMoneySection } from "./TaskMoneySection";

interface Props {
  task: TaskResponse;
  onClose: () => void;
  onUpdate: () => void;
}

const PRIORITY_OPTIONS = [1, 2, 3, 4, 5] as const;
const LIFE_AREAS = ["work", "personal"] as const;

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const toast = useToast();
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
  } = useTaskDetailModal({ task, onClose, onUpdate });

  const primary = primaryAction();
  const repeatLabel = repeatDisplayLabel(
    localTask.repeat,
    localTask.repeat_label,
  );
  const quotaRepeat = isQuotaRule(localTask.repeat);

  /** Delete at once; the toast's Undo restores it (no confirmation). */
  async function requestDelete() {
    const title = localTask.title;
    try {
      await handleDelete();
    } catch {
      toast({ message: "Couldn't delete that. Try again.", tone: "danger" });
      return;
    }
    toast({
      message: `Deleted "${title}".`,
      actionLabel: "Undo",
      onAction: () => {
        restoreTask(task.id)
          .then(onUpdate)
          .catch(() =>
            toast({ message: "Undo didn't go through.", tone: "danger" }),
          );
      },
    });
  }

  return (
    <Modal
      open
      onClose={repeatOpen ? closeRepeatEditor : onClose}
      size="md"
      ariaLabel={`Task #${localTask.reference_number}`}
      eyebrow={`#${localTask.reference_number}`}
      title={
        <ClickToEditField<string>
          value={localTask.title}
          active={editingField === "title"}
          onActivate={() => setEditingField("title")}
          onCancel={() => setEditingField(null)}
          onCommit={(v) => commitField("title", v.trim())}
          className="text-lg font-normal"
          renderDisplay={(v) => <span>{v}</span>}
          renderEdit={({ draft, setDraft, inputRef, commit, cancel }) => (
            <InlineInput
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
              className="w-full text-lg"
            />
          )}
        />
      }
      footer={
        <Button variant="danger-text" onClick={() => void requestDelete()}>
          Delete task
        </Button>
      }
    >
      <div className="space-y-4">
        <div>
          <SectionLabel as="div" className="mb-2">
            Status: {task.status}
          </SectionLabel>
          <div className="flex flex-wrap items-center gap-2">
            {primary ? (
              <Button onClick={() => void primary.onSelect()}>
                {primary.label}
              </Button>
            ) : null}
            <StatusMenu items={statusMenuItems()} />
          </div>

          {localTask.missed && (
            <Text
              as="p"
              variant="muted"
              className="mt-2"
              role="status"
              aria-label="Missed occurrence"
            >
              {MISSED_DETAIL_LABEL}
            </Text>
          )}

          {openForm === "schedule" && (
            <div className="mt-3 space-y-2 rounded border border-border-subtle bg-bg-page p-3">
              <Input
                type="date"
                value={scheduleDate}
                onChange={(e) => setScheduleDate(e.target.value)}
              />
              <Button
                onClick={() => void submitSchedule()}
                disabled={!scheduleDate}
              >
                Confirm schedule
              </Button>
            </div>
          )}

          {openForm === "defer" && (
            <div className="mt-3 space-y-2 rounded border border-border-subtle bg-bg-page p-3">
              <Input
                type="date"
                value={deferDate}
                onChange={(e) => setDeferDate(e.target.value)}
                placeholder="New date (optional)"
              />
              <Input
                type="text"
                value={deferReason}
                onChange={(e) => setDeferReason(e.target.value)}
                placeholder="Reason (optional)"
              />
              <Button onClick={() => void submitDefer()}>Confirm defer</Button>
            </div>
          )}

          {openForm === "skip" && (
            <div className="mt-3 space-y-2 rounded border border-border-subtle bg-bg-page p-3">
              <Input
                type="text"
                value={skipReason}
                onChange={(e) => setSkipReason(e.target.value)}
                placeholder="Reason (optional)"
              />
              <Button onClick={() => void submitSkip()}>Confirm skip</Button>
            </div>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs">
          <div>
            <Text variant="label" className="mb-1 block">
              Priority
            </Text>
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
            <Text variant="label" className="mb-1 block">
              Estimate
            </Text>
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
                <InlineInput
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
                  className="w-[60px] text-xs"
                />
              )}
            />
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Effort
            </Text>
            <Text variant="body">
              {localTask.effort_level && localTask.effort_category
                ? `${localTask.effort_level} · ${localTask.effort_category}`
                : "—"}
            </Text>
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Due date
            </Text>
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
                <InlineInput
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
                />
              )}
            />
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Scheduled date
            </Text>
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
                <InlineInput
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
                />
              )}
            />
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Scheduled time
            </Text>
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
                <InlineInput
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
                />
              )}
            />
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Goal
            </Text>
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
            <Text variant="label" className="mb-1 block">
              Life area
            </Text>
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
            <Text variant="label" className="mb-1 block">
              Repeat
            </Text>
            {canEditRepeat ? (
              <Button
                variant="ghost"
                size="sm"
                aria-label="Edit repeat"
                onClick={openRepeatEditor}
                className="px-2 py-0.5 text-xs"
              >
                {repeatLabel}
              </Button>
            ) : (
              <Text variant="body" aria-label="Repeat cadence">
                {repeatLabel ?? "—"}
              </Text>
            )}
          </div>
          <div>
            <Text variant="label" className="mb-1 block">
              Deferred
            </Text>
            <Text variant="body">{localTask.deferred_count}×</Text>
          </div>
        </div>

        {/* Money is finance-owned: planned cost, actual at My share, variance
            and linked expenses all come from the finance task-budget read. */}
        <TaskMoneySection
          taskId={localTask.id}
          taskStatus={localTask.status}
          hasDate={Boolean(localTask.scheduled_date || localTask.due_date)}
          taskDate={localTask.scheduled_date ?? localTask.due_date ?? null}
        />

        {saveError && (
          <Text
            as="p"
            role="alert"
            variant="label"
            className="mt-2 text-accent-red"
          >
            {saveError}
          </Text>
        )}

        {localTask.ai_reasoning && (
          <div>
            <SectionLabel className="mb-1 block">AI Reasoning</SectionLabel>
            <Text as="p" variant="muted" className="italic">
              {localTask.ai_reasoning}
            </Text>
          </div>
        )}

        <div className="mt-3 border-t pt-3">
          <SectionLabel className="mb-2 block">Comments</SectionLabel>
          <CommentThread parent={{ taskId: task.id }} />
        </div>

        {events.length > 0 && (
          <div>
            <SectionLabel className="mb-2 block">History</SectionLabel>
            <div className="space-y-1.5">
              {events.map((e) => (
                <Text key={e.id} variant="label" className="block">
                  <Text as="span" variant="label">
                    {new Date(e.created_at).toLocaleDateString()}
                  </Text>{" "}
                  {e.from_status} → {e.to_status}
                  {e.reason && <span className="italic"> — {e.reason}</span>}
                </Text>
              ))}
            </div>
          </div>
        )}
      </div>

      {repeatOpen && (
        <Modal open onClose={closeRepeatEditor} title="Repeat" size="sm">
          <RepeatEditor
            presentation="modal"
            value={repeatDraft}
            startDate={repeatStartDate}
            onChange={setRepeatDraft}
            onSave={() => void saveRepeat()}
            onRemove={() => void removeRepeat()}
            onCancel={closeRepeatEditor}
            removeHint={
              quotaRepeat
                ? "Future weeks stop; logged days stay."
                : "Future days stop; past days stay."
            }
          />
          {repeatError && (
            <p className="mt-2 text-xs text-accent-red">{repeatError}</p>
          )}
          {repeatSaving && (
            <p className="mt-2 text-xs text-text-dim">Saving…</p>
          )}
        </Modal>
      )}
    </Modal>
  );
}
