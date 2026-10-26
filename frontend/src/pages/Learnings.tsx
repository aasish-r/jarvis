import { useState, type FormEvent } from "react";
import { LearningDetailPanel } from "../components/LearningDetailPanel";
import { useLearningsPage } from "../hooks/useLearningsPage";
import { Heading, SectionLabel } from "../ui";
import type { EvidenceCounts, Learning } from "../types/learnings";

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
    createOpen,
    openCreate,
    toggleCreate,
    closeCreate,
    handleCreate,
    addEvidenceToSelected,
    updateSelected,
    archiveSelected,
  } = useLearningsPage();

  if (loading) {
    return <p className="text-sm italic text-text-dim">Loading...</p>;
  }

  if (isError) {
    return (
      <div className="max-w-[880px] mx-auto">
        <Heading variant="hero" as="h1">
          Learnings
        </Heading>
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
          <Heading variant="hero" as="h1" className="font-normal">
            Learnings
          </Heading>
          <p className="text-sm text-text-muted mt-2">
            Patterns from your journal that Jarvis should remember.
          </p>
        </div>
        <button
          onClick={toggleCreate}
          className="text-xs text-accent-gold hover:underline"
        >
          + New learning
        </button>
      </div>

      {createOpen ? (
        <LearningCreatePanel onCreate={handleCreate} onCancel={closeCreate} />
      ) : null}

      {learnings.length === 0 ? (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-lg font-normal text-text-primary mb-2">
            No learnings yet
          </h2>
          <p className="text-sm text-text-muted mb-5">
            Save lessons from journal entries so Jarvis can reinforce them
            later.
          </p>
          <button
            onClick={openCreate}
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
                onAddEvidence={addEvidenceToSelected}
                onUpdate={updateSelected}
                onArchive={archiveSelected}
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
          <SectionLabel>New learning</SectionLabel>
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
        <label className="block text-tiny font-medium text-text-muted">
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
        <label className="block text-tiny font-medium text-text-muted">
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
        <span className="text-label text-text-dim">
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
      <span className="text-label px-2 py-0.5 rounded-full bg-accent-gold-pale text-text-muted">
        Followed {counts.followed}
      </span>
      <span className="text-label px-2 py-0.5 rounded-full bg-danger-bg text-text-muted">
        Drifted {counts.drifted}
      </span>
      <span className="text-label px-2 py-0.5 rounded-full bg-bg-chip text-text-muted">
        Noticed {counts.noticed}
      </span>
    </div>
  );
}
