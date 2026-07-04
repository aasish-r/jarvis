import { useState, type FormEvent } from "react";
import { useLearnings } from "../hooks/useLearnings";
import { todayLocalIso } from "../lib/dates";
import type {
  EvidenceCounts,
  EvidencePolarity,
  Learning,
  LearningDetail,
  LearningEvidence,
  LearningPatch,
} from "../types/api";

const POLARITIES: EvidencePolarity[] = ["followed", "drifted", "noticed"];

export function Learnings() {
  const {
    learnings,
    selected,
    selectedId,
    setSelectedId,
    loading,
    detailLoading,
    detailError,
    isError,
    refetch,
    refetchDetail,
    create,
    update,
    archive,
    addEvidence,
  } = useLearnings();
  const [createOpen, setCreateOpen] = useState(false);

  async function handleCreate(payload: { title: string; lesson: string }) {
    try {
      const created = await create(payload);
      setSelectedId(created.id);
      setCreateOpen(false);
    } catch {
      throw new Error("Could not save learning.");
    }
  }

  if (loading) {
    return <p className="text-sm italic text-text-dim">Loading...</p>;
  }

  if (isError) {
    return (
      <div className="max-w-[880px] mx-auto">
        <h1 className="font-serif text-[22px] text-text-primary">Learnings</h1>
        <p className="text-sm text-text-muted mt-2">
          Could not load learnings.
        </p>
        <button
          onClick={() => refetch()}
          className="text-xs text-accent-gold hover:underline mt-2"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="max-w-[980px] mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
            Learnings
          </h1>
          <p className="text-sm text-text-muted mt-2">
            Patterns from your journal that Jarvis should remember.
          </p>
        </div>
        <button
          onClick={() => setCreateOpen((open) => !open)}
          className="text-xs text-accent-gold hover:underline"
        >
          + New learning
        </button>
      </div>

      {createOpen ? (
        <LearningCreatePanel
          onCreate={handleCreate}
          onCancel={() => setCreateOpen(false)}
        />
      ) : null}

      {learnings.length === 0 ? (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            No learnings yet
          </h2>
          <p className="text-sm text-text-muted mb-5">
            Save lessons from journal entries so Jarvis can reinforce them
            later.
          </p>
          <button
            onClick={() => setCreateOpen(true)}
            className="text-xs text-accent-gold hover:underline"
          >
            + Add your first learning
          </button>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[minmax(280px,0.9fr)_minmax(0,1.1fr)]">
          <div className="space-y-3">
            {learnings.map((learning) => (
              <LearningCard
                key={learning.id}
                learning={learning}
                selected={learning.id === selectedId}
                onSelect={() => setSelectedId(learning.id)}
              />
            ))}
          </div>

          <div>
            {detailLoading && !selected ? (
              <p className="text-sm italic text-text-dim">Loading...</p>
            ) : selectedId && detailError ? (
              <div className="rounded-md border border-border-default bg-bg-card p-4">
                <p className="text-sm text-text-muted">
                  Could not load the selected learning.
                </p>
                <button
                  onClick={() => refetchDetail()}
                  className="mt-2 text-xs text-accent-gold hover:underline"
                >
                  Retry
                </button>
              </div>
            ) : selected ? (
              <LearningDetailPanel
                key={selected.id}
                learning={selected}
                onAddEvidence={(payload) =>
                  addEvidence({ learningId: selected.id, payload })
                }
                onUpdate={(patch) => update({ id: selected.id, patch })}
                onArchive={async () => {
                  await archive(selected.id);
                  setSelectedId(null);
                }}
              />
            ) : (
              <p className="text-sm italic text-text-dim">Select a learning.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function LearningCreatePanel({
  onCreate,
  onCancel,
}: {
  onCreate: (payload: { title: string; lesson: string }) => Promise<void>;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [lesson, setLesson] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedTitle = title.trim();
    const trimmedLesson = lesson.trim();

    if (!trimmedTitle || !trimmedLesson) {
      setError("Add both a title and lesson.");
      return;
    }

    setError(null);
    try {
      await onCreate({ title: trimmedTitle, lesson: trimmedLesson });
      setTitle("");
      setLesson("");
    } catch {
      setError("Could not save learning.");
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="mb-5 rounded-md border border-border-default bg-bg-card p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
            New learning
          </p>
          <p className="mt-1 text-xs text-text-muted">
            Patterns from your journal that Jarvis should remember.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          className="text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <label className="block text-[10px] font-medium text-text-muted">
          Title
          <input
            value={title}
            onChange={(event) => {
              setTitle(event.target.value);
              setError(null);
            }}
            className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold"
          />
        </label>
        <label className="block text-[10px] font-medium text-text-muted">
          Lesson
          <textarea
            value={lesson}
            onChange={(event) => {
              setLesson(event.target.value);
              setError(null);
            }}
            rows={3}
            className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold resize-none"
          />
        </label>
      </div>

      {error ? <p className="mt-3 text-xs text-accent-red">{error}</p> : null}

      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-md border border-border-default px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
        <button
          type="submit"
          className="rounded-md bg-accent-gold px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-gold-dark"
        >
          Save learning
        </button>
      </div>
    </form>
  );
}

function LearningCard({
  learning,
  selected,
  onSelect,
}: {
  learning: Learning;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`w-full text-left bg-bg-card border rounded-md p-4 hover:border-accent-gold-soft ${
        selected ? "border-accent-gold-soft" : "border-border-default"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-sm font-medium text-text-primary">
          {learning.title}
        </h2>
        <span className="text-[11px] text-text-dim">
          {Object.values(learning.evidence_counts).reduce((a, b) => a + b, 0)}{" "}
          entries
        </span>
      </div>
      <p className="text-xs text-text-muted mt-2 line-clamp-2">
        {learning.reframe || learning.lesson}
      </p>
      <EvidenceChips counts={learning.evidence_counts} />
    </button>
  );
}

function EvidenceChips({ counts }: { counts: EvidenceCounts }) {
  return (
    <div className="flex flex-wrap gap-1.5 mt-3">
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#e9f5ec] text-text-muted">
        Followed {counts.followed}
      </span>
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#f7e9df] text-text-muted">
        Drifted {counts.drifted}
      </span>
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-bg-chip text-text-muted">
        Noticed {counts.noticed}
      </span>
    </div>
  );
}

function LearningDetailPanel({
  learning,
  onAddEvidence,
  onUpdate,
  onArchive,
}: {
  learning: LearningDetail;
  onAddEvidence: (payload: {
    occurred_on: string;
    polarity: EvidencePolarity;
    summary: string;
    quote: null;
    input_source_id: null;
  }) => Promise<unknown>;
  onUpdate: (patch: LearningPatch) => Promise<unknown>;
  onArchive: () => Promise<void>;
}) {
  const [editOpen, setEditOpen] = useState(false);
  const [draft, setDraft] = useState(() => learningToDraft(learning));
  const [error, setError] = useState<string | null>(null);

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = draftToPatch(draft);
    if (!next.title || !next.lesson) {
      setError("Add both a title and lesson.");
      return;
    }

    setError(null);
    try {
      await onUpdate(next);
      setDraft({
        title: next.title,
        lesson: next.lesson,
        trigger_pattern: next.trigger_pattern ?? "",
        reframe: next.reframe ?? "",
        jarvis_reminder: next.jarvis_reminder ?? "",
        tags: (next.tags ?? []).join(", "),
      });
      setEditOpen(false);
    } catch {
      setError("Could not save changes.");
    }
  }

  return (
    <div className="bg-bg-card border border-border-default rounded-md p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
            Selected learning
          </p>
          <h2 className="font-serif text-[20px] text-text-primary">
            {learning.title}
          </h2>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => {
              setEditOpen((open) => {
                if (open) setDraft(learningToDraft(learning));
                return !open;
              });
              setError(null);
            }}
            className="text-xs text-text-muted hover:text-text-primary"
          >
            {editOpen ? "Close" : "Edit"}
          </button>
          <button
            onClick={async () => {
              try {
                await onArchive();
              } catch {
                setError("Could not archive learning.");
              }
            }}
            className="text-xs text-text-muted hover:text-accent-red"
          >
            Archive
          </button>
        </div>
      </div>

      {error ? <p className="mt-3 text-xs text-accent-red">{error}</p> : null}

      {editOpen ? (
        <form
          onSubmit={handleSave}
          className="mt-4 rounded-md border border-border-subtle bg-bg-edit p-4"
        >
          <div className="grid gap-3 md:grid-cols-2">
            <label className="block text-[10px] font-medium text-text-muted">
              Title
              <input
                value={draft.title}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    title: event.target.value,
                  }))
                }
                className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold"
              />
            </label>
            <label className="block text-[10px] font-medium text-text-muted">
              Tags
              <input
                value={draft.tags}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    tags: event.target.value,
                  }))
                }
                placeholder="focus, planning"
                className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold"
              />
            </label>
          </div>

          <label className="block mt-3 text-[10px] font-medium text-text-muted">
            Lesson
            <textarea
              value={draft.lesson}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  lesson: event.target.value,
                }))
              }
              rows={3}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold resize-none"
            />
          </label>

          <div className="grid gap-3 md:grid-cols-2 mt-3">
            <label className="block text-[10px] font-medium text-text-muted">
              Trigger pattern
              <textarea
                value={draft.trigger_pattern}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    trigger_pattern: event.target.value,
                  }))
                }
                rows={2}
                className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold resize-none"
              />
            </label>
            <label className="block text-[10px] font-medium text-text-muted">
              Reframe
              <textarea
                value={draft.reframe}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    reframe: event.target.value,
                  }))
                }
                rows={2}
                className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold resize-none"
              />
            </label>
          </div>

          <label className="block mt-3 text-[10px] font-medium text-text-muted">
            Jarvis reminder
            <textarea
              value={draft.jarvis_reminder}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  jarvis_reminder: event.target.value,
                }))
              }
              rows={2}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold resize-none"
            />
          </label>

          <div className="mt-4 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setDraft(learningToDraft(learning));
                setEditOpen(false);
                setError(null);
              }}
              className="rounded-md border border-border-default px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-md bg-accent-gold px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-gold-dark"
            >
              Save changes
            </button>
          </div>
        </form>
      ) : (
        <>
          <Section label="Lesson" value={learning.lesson} />
          <Section label="Trigger pattern" value={learning.trigger_pattern} />
          <Section label="Reframe" value={learning.reframe} />
          <Section label="Jarvis reminder" value={learning.jarvis_reminder} />
        </>
      )}

      <div className="grid md:grid-cols-3 gap-3 mt-5">
        {POLARITIES.map((polarity) => (
          <EvidenceColumn
            key={`${learning.id}-${polarity}`}
            polarity={polarity}
            evidence={learning.evidence}
            onAddEvidence={onAddEvidence}
          />
        ))}
      </div>

      <div className="mt-5 border-t border-border-subtle pt-4">
        <h3 className="text-xs font-medium text-text-primary">
          Where this can help next
        </h3>
        <p className="text-xs text-text-muted mt-2">
          Planner and journal extraction can use this as context when the same
          pattern appears.
        </p>
      </div>
    </div>
  );
}

function learningToDraft(learning: LearningDetail) {
  return {
    title: learning.title,
    lesson: learning.lesson,
    trigger_pattern: learning.trigger_pattern ?? "",
    reframe: learning.reframe ?? "",
    jarvis_reminder: learning.jarvis_reminder ?? "",
    tags: learning.tags.join(", "),
  };
}

function draftToPatch(
  draft: ReturnType<typeof learningToDraft>,
): LearningPatch {
  const tags = draft.tags
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);

  return {
    title: draft.title.trim(),
    lesson: draft.lesson.trim(),
    trigger_pattern: draft.trigger_pattern.trim() || null,
    reframe: draft.reframe.trim() || null,
    jarvis_reminder: draft.jarvis_reminder.trim() || null,
    tags,
  };
}

function EvidenceColumn({
  polarity,
  evidence,
  onAddEvidence,
}: {
  polarity: EvidencePolarity;
  evidence: LearningEvidence[];
  onAddEvidence: (payload: {
    occurred_on: string;
    polarity: EvidencePolarity;
    summary: string;
    quote: null;
    input_source_id: null;
  }) => Promise<unknown>;
}) {
  const items = evidence.filter((item) => item.polarity === polarity);
  const [formOpen, setFormOpen] = useState(false);
  const [occurredOn, setOccurredOn] = useState(todayDate());
  const [summary, setSummary] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedSummary = summary.trim();

    if (!occurredOn || !trimmedSummary) {
      setError("Add both a date and summary.");
      return;
    }

    setError(null);
    try {
      await onAddEvidence({
        occurred_on: occurredOn,
        polarity,
        summary: trimmedSummary,
        quote: null,
        input_source_id: null,
      });
      setSummary("");
      setOccurredOn(todayDate());
      setFormOpen(false);
    } catch {
      setError("Could not save evidence.");
    }
  }

  return (
    <div className="border border-border-subtle rounded-md p-3">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-xs font-medium text-text-primary capitalize">
          {polarity}
        </h3>
        <button
          type="button"
          onClick={() => setFormOpen((open) => !open)}
          className="text-[11px] text-accent-gold hover:underline"
          aria-label={`Add ${polarity} evidence`}
        >
          + Add
        </button>
      </div>

      {formOpen ? (
        <form
          onSubmit={handleSubmit}
          className="mt-3 space-y-2 rounded-md bg-bg-edit p-3"
        >
          <label className="block text-[10px] font-medium text-text-muted">
            Occurred on
            <input
              type="date"
              value={occurredOn}
              onChange={(event) => {
                setOccurredOn(event.target.value);
                setError(null);
              }}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-gold"
            />
          </label>
          <label className="block text-[10px] font-medium text-text-muted">
            Summary
            <textarea
              value={summary}
              onChange={(event) => {
                setSummary(event.target.value);
                setError(null);
              }}
              rows={3}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-gold resize-none"
            />
          </label>
          {error ? (
            <p className="text-[11px] text-accent-red">{error}</p>
          ) : null}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setFormOpen(false);
                setError(null);
              }}
              className="rounded-md border border-border-default px-2 py-1 text-[11px] text-text-muted hover:text-text-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-md bg-accent-gold px-2 py-1 text-[11px] font-medium text-white hover:bg-accent-gold-dark"
            >
              Save evidence
            </button>
          </div>
        </form>
      ) : null}

      <div className="mt-2 space-y-2">
        {items.length === 0 ? (
          <p className="text-xs italic text-text-dim">No evidence yet.</p>
        ) : (
          items.map((item) => (
            <p key={item.id} className="text-xs text-text-muted">
              <span className="text-text-dim">{item.occurred_on}:</span>{" "}
              <span>{item.summary}</span>
            </p>
          ))
        )}
      </div>
    </div>
  );
}

function todayDate() {
  return todayLocalIso();
}

function Section({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;

  return (
    <div className="mt-4">
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
        {label}
      </p>
      <p className="text-sm text-text-secondary mt-1">{value}</p>
    </div>
  );
}
