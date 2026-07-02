import { useLearnings } from "../hooks/useLearnings";
import type {
  EvidenceCounts,
  EvidencePolarity,
  Learning,
  LearningDetail,
  LearningEvidence,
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
    isError,
    refetch,
    create,
    archive,
  } = useLearnings();

  async function handleQuickCreate() {
    const title = window.prompt("Learning title");
    if (!title?.trim()) return;
    const lesson = window.prompt("What should Jarvis remember?", title);
    if (!lesson?.trim()) return;
    const created = await create({ title: title.trim(), lesson: lesson.trim() });
    setSelectedId(created.id);
  }

  if (loading) {
    return <p className="text-sm italic text-text-dim">Loading...</p>;
  }

  if (isError) {
    return (
      <div className="max-w-[880px] mx-auto">
        <h1 className="font-serif text-[22px] text-text-primary">Learnings</h1>
        <p className="text-sm text-text-muted mt-2">Could not load learnings.</p>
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
          onClick={handleQuickCreate}
          className="text-xs text-accent-gold hover:underline"
        >
          + New learning
        </button>
      </div>

      {learnings.length === 0 ? (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            No learnings yet
          </h2>
          <p className="text-sm text-text-muted mb-5">
            Save lessons from journal entries so Jarvis can reinforce them later.
          </p>
          <button
            onClick={handleQuickCreate}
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
            ) : selected ? (
              <LearningDetailPanel
                learning={selected}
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
        <h2 className="text-sm font-medium text-text-primary">{learning.title}</h2>
        <span className="text-[11px] text-text-dim">
          {Object.values(learning.evidence_counts).reduce((a, b) => a + b, 0)} notices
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
  onArchive,
}: {
  learning: LearningDetail;
  onArchive: () => void;
}) {
  return (
    <div className="bg-bg-card border border-border-default rounded-md p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
            Selected learning
          </p>
          <h2 className="font-serif text-[20px] text-text-primary">{learning.title}</h2>
        </div>
        <button onClick={onArchive} className="text-xs text-text-muted hover:text-accent-red">
          Archive
        </button>
      </div>

      <Section label="Lesson" value={learning.lesson} />
      <Section label="Trigger pattern" value={learning.trigger_pattern} />
      <Section label="Reframe" value={learning.reframe} />
      <Section label="Jarvis reminder" value={learning.jarvis_reminder} />

      <div className="grid md:grid-cols-3 gap-3 mt-5">
        {POLARITIES.map((polarity) => (
          <EvidenceColumn
            key={polarity}
            polarity={polarity}
            evidence={learning.evidence}
          />
        ))}
      </div>

      <div className="mt-5 border-t border-border-subtle pt-4">
        <h3 className="text-xs font-medium text-text-primary">Where this can help next</h3>
        <p className="text-xs text-text-muted mt-2">
          Planner and journal extraction can use this as context when the same pattern appears.
        </p>
      </div>
    </div>
  );
}

function EvidenceColumn({
  polarity,
  evidence,
}: {
  polarity: EvidencePolarity;
  evidence: LearningEvidence[];
}) {
  const items = evidence.filter((item) => item.polarity === polarity);

  return (
    <div className="border border-border-subtle rounded-md p-3">
      <h3 className="text-xs font-medium text-text-primary capitalize">{polarity}</h3>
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
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">{label}</p>
      <p className="text-sm text-text-secondary mt-1">{value}</p>
    </div>
  );
}
