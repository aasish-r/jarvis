import { useState } from "react";
import { GuidelineCard } from "../components/GuidelineCard";
import { GuidelineModal } from "../components/GuidelineModal";
import { useGuidelines } from "../hooks/useGuidelines";
import type { Guideline, GuidelineCreate, GuidelinePatch } from "../types/api";

const ARCHIVE_PROMPT =
  "Archive this guideline? It will stop affecting plans. You can restore it later from the archived list.";

interface ModalState {
  open: boolean;
  mode: "create" | "edit";
  initial?: Guideline;
}

export function Guidelines() {
  const { guidelines, loading, isError, refetch, create, update, archive } =
    useGuidelines();

  const [draft, setDraft] = useState("");
  const [draftError, setDraftError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [modal, setModal] = useState<ModalState>({
    open: false,
    mode: "create",
  });

  function openEditModal(g: Guideline) {
    setModal({ open: true, mode: "edit", initial: g });
  }

  function closeModal() {
    setModal((m) => ({ ...m, open: false }));
  }

  async function handleSave(payload: GuidelineCreate | GuidelinePatch) {
    if (modal.mode === "edit" && modal.initial) {
      await update({
        id: modal.initial.id,
        patch: payload as GuidelinePatch,
      });
    }
  }

  async function handleArchive(g: Guideline) {
    if (window.confirm(ARCHIVE_PROMPT)) {
      try {
        await archive(g.id);
      } catch (err) {
        console.error("Archive failed", err);
      }
    }
  }

  async function handleQuickAdd() {
    const text = draft.trim();
    if (!text) {
      setDraftError("Write the guideline text.");
      return;
    }
    setSubmitting(true);
    setDraftError("");
    try {
      await create({ text });
      setDraft("");
    } catch (err) {
      console.error("Create guideline failed", err);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-[640px] mx-auto">
      <div className="flex items-end justify-between gap-4 mb-2">
        <div>
          <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
            My Guidelines
          </h1>
          <p className="text-sm text-text-muted mt-1">
            Your coaching contracts with Jarvis. AI uses these to plan and
            evaluate your day.
          </p>
        </div>
        <div className="text-[11px] text-text-dim whitespace-nowrap">
          {guidelines.length} active
        </div>
      </div>

      <div className="bg-bg-card border border-border-default rounded-lg p-3 mb-5">
        <div className="flex items-start gap-2">
          <span className="mt-1 text-[14px]">✨</span>
          <div className="flex-1">
            <input
              type="text"
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                if (draftError) setDraftError("");
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void handleQuickAdd();
                }
              }}
              placeholder="Add a guideline… e.g. sleep by midnight"
              className={
                draftError
                  ? "w-full border border-accent-red rounded-md px-3 py-2 text-[13px] bg-bg-page focus:outline-none focus:border-accent-red"
                  : "w-full border border-border-default rounded-md px-3 py-2 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus"
              }
            />
            <p className="text-[11px] text-text-dim mt-1 ml-0.5">
              AI will help interpret and refine it after you save.
            </p>
            {draftError && (
              <p className="text-[11px] text-accent-red mt-1 ml-0.5">
                {draftError}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={() => void handleQuickAdd()}
            disabled={submitting}
            className="text-[12px] font-medium bg-bg-button-primary text-text-oncard-dark rounded-md px-3 py-2 disabled:opacity-70"
          >
            {submitting ? "Creating…" : "+ Add guideline"}
          </button>
        </div>
      </div>

      {loading && <p className="text-sm italic text-text-dim">Loading…</p>}

      {!loading && isError && (
        <div className="bg-bg-card border border-border-default rounded-md p-4">
          <h2 className="text-accent-red font-medium">
            Couldn't load Guidelines
          </h2>
          <p className="text-sm text-text-muted mt-1">
            Check your connection and try again. If this keeps happening, the
            server may be down.
          </p>
          <button
            type="button"
            onClick={() => refetch()}
            className="text-xs text-accent-gold hover:underline mt-2"
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !isError && guidelines.length === 0 && (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            No guidelines yet
          </h2>
          <p className="text-sm text-text-muted">
            Add a plain-language coaching contract. Jarvis will turn it into a
            plan constraint.
          </p>
        </div>
      )}

      {!loading && !isError && guidelines.length > 0 && (
        <div className="space-y-3">
          {guidelines.map((g) => (
            <GuidelineCard
              key={g.id}
              guideline={g}
              onEdit={() => openEditModal(g)}
              onTogglePill={() => void update({ id: g.id, patch: { is_hard: !g.is_hard } })}
              onArchive={() => void handleArchive(g)}
            />
          ))}
        </div>
      )}

      <GuidelineModal
        open={modal.open}
        mode={modal.mode}
        initial={modal.initial}
        onClose={closeModal}
        onSave={handleSave}
      />
    </div>
  );
}
