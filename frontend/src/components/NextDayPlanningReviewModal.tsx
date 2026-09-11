import { useState } from "react";
import type { Suggestion } from "../types/api";

interface Props {
  suggestions: Suggestion[];
  onClose: () => void;
  onContinue: () => void;
  onApprove: (id: string) => Promise<unknown>;
  onDismiss: (id: string) => Promise<unknown>;
  onEdit: (id: string, parsedData: Record<string, unknown>) => Promise<unknown>;
}

export function NextDayPlanningReviewModal({ suggestions, onClose, onContinue, onApprove, onDismiss, onEdit }: Props) {
  const [selected, setSelected] = useState<Suggestion | null>(null);
  const [priority, setPriority] = useState("3");
  const [dueDate, setDueDate] = useState("");
  if (selected) {
    const isUpdate = selected.type === "task_update";
    return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 px-4">
      <section role="dialog" aria-modal="true" aria-label="Edit planning suggestion" className="w-full max-w-[440px] rounded-lg border border-border-default bg-bg-card p-5 shadow-floating">
        <h2 className="font-serif text-hero text-text-primary">Review change</h2>
        <p className="mt-2 text-sm text-text-muted">{selected.body_text}</p>
        {isUpdate && <div className="mt-4 grid grid-cols-2 gap-3">
          <label className="text-xs text-text-muted">Priority<input aria-label="Priority" type="number" min="1" max="5" value={priority} onChange={(e) => setPriority(e.target.value)} className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1 text-text-primary" /></label>
          <label className="text-xs text-text-muted">Due date<input aria-label="Due date" type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1 text-text-primary" /></label>
        </div>}
        <div className="mt-5 flex justify-between gap-2"><button type="button" onClick={() => setSelected(null)} className="text-xs text-text-dim">Back</button><div className="flex gap-2"><button type="button" onClick={async () => { await onDismiss(selected.id); setSelected(null); }} className="rounded border border-border-default px-3 py-2 text-xs text-text-muted">Dismiss</button><button type="button" onClick={async () => { await onEdit(selected.id, { ...(isUpdate ? { priority: Number(priority), ...(dueDate ? { due_date: dueDate } : {}) } : { prefer_tomorrow: true }) }); await onApprove(selected.id); setSelected(null); }} className="rounded bg-bg-button-primary px-3 py-2 text-xs font-medium text-text-oncard-dark">Approve</button></div></div>
      </section>
    </div>;
  }
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 px-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
    <section role="dialog" aria-modal="true" aria-label="Ready to plan tomorrow" className="w-full max-w-[560px] rounded-lg border border-border-default bg-bg-card p-5 shadow-floating">
      <p className="text-micro uppercase tracking-label text-text-dim">From tonight's journal</p><h2 className="mt-1 font-serif text-hero font-normal text-text-primary">Ready to plan tomorrow?</h2><p className="mt-2 text-sm text-text-muted">Review planning changes before Calendar builds your draft.</p>
      <div className="mt-5 space-y-2">{suggestions.length ? suggestions.map((s) => <button key={s.id} type="button" onClick={() => { setSelected(s); setPriority(String(s.parsed_data.priority ?? 3)); setDueDate(String(s.parsed_data.due_date ?? "")); }} className="w-full rounded-md border border-border-default p-3 text-left hover:bg-bg-page"><span className="text-micro uppercase tracking-label text-text-dim">{s.type === "task_update" ? "Task update" : "Tomorrow candidate"}</span><span className="mt-1 block text-sm text-text-primary">{s.body_text}</span></button>) : <p className="rounded-md border border-border-subtle bg-bg-page p-3 text-sm text-text-muted">No planning changes need review.</p>}</div>
      <div className="mt-5 flex items-center justify-between"><button type="button" onClick={onClose} className="text-xs text-text-dim hover:text-text-primary">Close</button><button type="button" onClick={onContinue} disabled={suggestions.length > 0} className="rounded-md bg-bg-button-primary px-3 py-2 text-xs font-medium text-text-oncard-dark disabled:cursor-not-allowed disabled:opacity-50">Continue to tomorrow's calendar →</button></div>
    </section>
  </div>;
}
