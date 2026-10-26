import { useLearningDetailPanel } from "../hooks/useLearningDetailPanel";
import { useLearningEvidenceForm } from "../hooks/useLearningEvidenceForm";
import { SectionLabel } from "../ui";
import type {
  EvidencePolarity,
  LearningDetail,
  LearningEvidence,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/learnings";

const POLARITIES: EvidencePolarity[] = ["followed", "drifted", "noticed"];

/**
 * One learning's full record: the lesson fields, inline editing, archive, and
 * the three dated evidence columns. Shared by the Learnings page and the
 * board's learning-detail modal so both surfaces edit the same thing the same
 * way.
 *
 * Callers remount this with a `key` when the learning changes, so drafts reset
 * by remount rather than by an effect.
 */
export function LearningDetailPanel({
  learning,
  onAddEvidence,
  onUpdate,
  onArchive,
}: {
  learning: LearningDetail;
  onAddEvidence: (payload: LearningEvidenceCreate) => Promise<unknown>;
  onUpdate: (patch: LearningPatch) => Promise<unknown>;
  onArchive: () => Promise<void>;
}) {
  const {
    editOpen,
    draft,
    setDraft,
    error,
    handleSave,
    toggleEdit,
    cancelEdit,
    handleArchive,
  } = useLearningDetailPanel({ learning, onUpdate, onArchive });

  return (
    <div className="bg-bg-card border border-border-default rounded-md p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <SectionLabel className="mb-2">Selected learning</SectionLabel>
          <h2 className="font-serif text-xl text-text-primary">
            {learning.title}
          </h2>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={toggleEdit}
            className="text-xs text-text-muted hover:text-text-primary"
          >
            {editOpen ? "Close" : "Edit"}
          </button>
          <button
            onClick={handleArchive}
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
            <label className="block text-tiny font-medium text-text-muted">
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
            <label className="block text-tiny font-medium text-text-muted">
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

          <label className="block mt-3 text-tiny font-medium text-text-muted">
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
            <label className="block text-tiny font-medium text-text-muted">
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
            <label className="block text-tiny font-medium text-text-muted">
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

          <label className="block mt-3 text-tiny font-medium text-text-muted">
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
              onClick={cancelEdit}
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

function EvidenceColumn({
  polarity,
  evidence,
  onAddEvidence,
}: {
  polarity: EvidencePolarity;
  evidence: LearningEvidence[];
  onAddEvidence: (payload: LearningEvidenceCreate) => Promise<unknown>;
}) {
  const items = evidence.filter((item) => item.polarity === polarity);
  const {
    formOpen,
    occurredOn,
    summary,
    error,
    changeOccurredOn,
    changeSummary,
    toggleForm,
    cancelForm,
    handleSubmit,
  } = useLearningEvidenceForm({ polarity, onAddEvidence });

  return (
    <div className="border border-border-subtle rounded-md p-3">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-xs font-medium text-text-primary capitalize">
          {polarity}
        </h3>
        <button
          type="button"
          onClick={toggleForm}
          className="text-label text-accent-gold hover:underline"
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
          <label className="block text-tiny font-medium text-text-muted">
            Occurred on
            <input
              type="date"
              value={occurredOn}
              onChange={(event) => changeOccurredOn(event.target.value)}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-gold"
            />
          </label>
          <label className="block text-tiny font-medium text-text-muted">
            Summary
            <textarea
              value={summary}
              onChange={(event) => changeSummary(event.target.value)}
              rows={3}
              className="mt-1 w-full rounded-md border border-border-default bg-bg-page px-2 py-1.5 text-xs text-text-primary outline-none focus:border-accent-gold resize-none"
            />
          </label>
          {error ? <p className="text-label text-accent-red">{error}</p> : null}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={cancelForm}
              className="rounded-md border border-border-default px-2 py-1 text-label text-text-muted hover:text-text-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-md bg-accent-gold px-2 py-1 text-label font-medium text-white hover:bg-accent-gold-dark"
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

function Section({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;

  return (
    <div className="mt-4">
      <SectionLabel as="p">{label}</SectionLabel>
      <p className="text-sm text-text-secondary mt-1">{value}</p>
    </div>
  );
}
