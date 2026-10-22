import { useState } from "react";
import type { Suggestion } from "../types/api";
import { Button, Input, Modal } from "../ui";

interface Props {
  suggestions: Suggestion[];
  onClose: () => void;
  onContinue: () => void;
  onApprove: (id: string) => Promise<unknown>;
  onDismiss: (id: string) => Promise<unknown>;
  onEdit: (id: string, parsedData: Record<string, unknown>) => Promise<unknown>;
}

export function NextDayPlanningReviewModal({
  suggestions,
  onClose,
  onContinue,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const [selected, setSelected] = useState<Suggestion | null>(null);
  const [priority, setPriority] = useState("3");
  const [dueDate, setDueDate] = useState("");

  if (selected) {
    const isUpdate = selected.type === "task_update";
    return (
      <Modal
        open
        onClose={() => setSelected(null)}
        title="Review change"
        size="md"
        showClose={false}
        footer={
          <>
            <Button variant="text" onClick={() => setSelected(null)}>
              Back
            </Button>
            <Button
              variant="ghost"
              onClick={async () => {
                await onDismiss(selected.id);
                setSelected(null);
              }}
            >
              Dismiss
            </Button>
            <Button
              onClick={async () => {
                await onEdit(selected.id, {
                  ...(isUpdate
                    ? {
                        priority: Number(priority),
                        ...(dueDate ? { due_date: dueDate } : {}),
                      }
                    : { prefer_tomorrow: true }),
                });
                await onApprove(selected.id);
                setSelected(null);
              }}
            >
              Approve
            </Button>
          </>
        }
      >
        <p className="text-sm text-text-muted">{selected.body_text}</p>
        {isUpdate && (
          <div className="mt-4 grid grid-cols-2 gap-3">
            <label className="text-xs text-text-muted">
              Priority
              <Input
                aria-label="Priority"
                type="number"
                min="1"
                max="5"
                className="mt-1"
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
              />
            </label>
            <label className="text-xs text-text-muted">
              Due date
              <Input
                aria-label="Due date"
                type="date"
                className="mt-1"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </label>
          </div>
        )}
      </Modal>
    );
  }

  return (
    <Modal
      open
      onClose={onClose}
      eyebrow="From tonight's journal"
      title="Ready to plan tomorrow?"
      size="lg"
      footer={
        <>
          <Button variant="text" onClick={onClose}>
            Close
          </Button>
          <Button onClick={onContinue} disabled={suggestions.length > 0}>
            Continue to tomorrow's calendar →
          </Button>
        </>
      }
    >
      <p className="text-sm text-text-muted">
        Review planning changes before Calendar builds your draft.
      </p>
      <div className="mt-5 space-y-2">
        {suggestions.length ? (
          suggestions.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => {
                setSelected(s);
                setPriority(String(s.parsed_data.priority ?? 3));
                setDueDate(String(s.parsed_data.due_date ?? ""));
              }}
              className="w-full rounded-md border border-border-default p-3 text-left hover:bg-bg-page"
            >
              <span className="text-micro uppercase tracking-label text-text-dim">
                {s.type === "task_update"
                  ? "Task update"
                  : "Tomorrow candidate"}
              </span>
              <span className="mt-1 block text-sm text-text-primary">
                {s.body_text}
              </span>
            </button>
          ))
        ) : (
          <p className="rounded-md border border-border-subtle bg-bg-page p-3 text-sm text-text-muted">
            No planning changes need review.
          </p>
        )}
      </div>
    </Modal>
  );
}
