import { useEffect, useRef, useState } from "react";
import { GuidelineCard } from "../components/GuidelineCard";
import { GuidelineModal } from "../components/GuidelineModal";
import { useGuidelines } from "../hooks/useGuidelines";
import type {
  Guideline,
  GuidelineCreate,
  GuidelineKind,
  GuidelinePatch,
} from "../types/api";

type FilterValue = "all" | "time_budget" | "rule" | "generic";

const ARCHIVE_PROMPT =
  "Archive this guideline? It will stop affecting plans. You can restore it later from the archived list.";

interface ModalState {
  open: boolean;
  mode: "create" | "edit";
  kind: GuidelineKind;
  initial?: Guideline;
}

export function Guidelines() {
  const { guidelines, loading, isError, refetch, create, update, archive } =
    useGuidelines();

  const [filter, setFilter] = useState<FilterValue>("all");
  const [kindPicker, setKindPicker] = useState(false);
  const [modal, setModal] = useState<ModalState>({
    open: false,
    mode: "create",
    kind: "time_budget",
  });

  const pickerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!kindPicker) return;
    function close(e: MouseEvent) {
      if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) {
        setKindPicker(false);
      }
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [kindPicker]);

  const total = guidelines.length;
  const budgetCount = guidelines.filter((g) => g.kind === "time_budget").length;
  const ruleCount = guidelines.filter((g) => g.kind === "rule").length;
  const genericCount = guidelines.filter((g) => g.kind === "generic").length;

  const filtered =
    filter === "all" ? guidelines : guidelines.filter((g) => g.kind === filter);

  function openCreateModal(kind: GuidelineKind) {
    setKindPicker(false);
    setModal({ open: true, mode: "create", kind });
  }

  function openEditModal(g: Guideline) {
    setModal({ open: true, mode: "edit", kind: g.kind, initial: g });
  }

  function closeModal() {
    setModal((m) => ({ ...m, open: false }));
  }

  async function handleSave(payload: GuidelineCreate | GuidelinePatch) {
    if (modal.mode === "create") {
      await create(payload as GuidelineCreate);
    } else if (modal.initial) {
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

  async function handleTogglePill(g: Guideline) {
    try {
      await update({ id: g.id, patch: { is_hard: !g.is_hard } });
    } catch (err) {
      console.error("Toggle is_hard failed", err);
    }
  }

  const filterPillBase = "px-3 py-1 rounded-full text-[12px] transition-colors";
  const filterPillActive = `${filterPillBase} bg-bg-card shadow-sm text-text-primary font-medium`;
  const filterPillIdle = `${filterPillBase} text-text-muted hover:text-text-primary`;

  return (
    <div className="max-w-[640px] mx-auto">
      <div className="flex items-center justify-between mb-2">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Guidelines
        </h1>
        <div ref={pickerRef} className="relative">
          <button
            type="button"
            onClick={() => setKindPicker((o) => !o)}
            className="text-xs text-accent-gold hover:underline"
          >
            + New guideline
          </button>
          {kindPicker && (
            <div
              role="menu"
              className="absolute top-full right-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating z-10 py-1 min-w-[140px]"
            >
              <button
                type="button"
                role="menuitem"
                onClick={() => openCreateModal("time_budget")}
                className="block w-full text-left px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
              >
                Time budget
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => openCreateModal("rule")}
                className="block w-full text-left px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
              >
                Rule
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => openCreateModal("generic")}
                className="block w-full text-left px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
              >
                Custom guideline
              </button>
            </div>
          )}
        </div>
      </div>
      <p className="text-sm text-text-muted mb-6">
        Tell Jarvis your time budgets and scheduling rules. Soft = warning. Hard
        = blocker.
      </p>

      {/* Filter pills (only when at least one guideline) */}
      {!loading && !isError && total > 0 && (
        <div className="bg-bg-chip rounded-full p-1 inline-flex gap-1 mb-4">
          <button
            type="button"
            aria-pressed={filter === "all"}
            onClick={() => setFilter("all")}
            className={filter === "all" ? filterPillActive : filterPillIdle}
          >
            All · {total}
          </button>
          <button
            type="button"
            aria-pressed={filter === "time_budget"}
            onClick={() => setFilter("time_budget")}
            className={
              filter === "time_budget" ? filterPillActive : filterPillIdle
            }
          >
            Budgets · {budgetCount}
          </button>
          <button
            type="button"
            aria-pressed={filter === "rule"}
            onClick={() => setFilter("rule")}
            className={filter === "rule" ? filterPillActive : filterPillIdle}
          >
            Rules · {ruleCount}
          </button>
          <button
            type="button"
            aria-pressed={filter === "generic"}
            onClick={() => setFilter("generic")}
            className={filter === "generic" ? filterPillActive : filterPillIdle}
          >
            Custom · {genericCount}
          </button>
        </div>
      )}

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

      {/* Empty state — no guidelines at all and on All filter */}
      {!loading && !isError && total === 0 && filter === "all" && (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            Set up your Guidelines
          </h2>
          <p className="text-sm text-text-muted mb-5">
            Tell Jarvis your time budgets and scheduling rules so it can plan
            your days within them.
          </p>
          <div className="flex justify-center gap-3">
            <button
              type="button"
              onClick={() => openCreateModal("time_budget")}
              className="text-xs text-accent-gold hover:underline"
            >
              + Add a budget
            </button>
            <button
              type="button"
              onClick={() => openCreateModal("rule")}
              className="text-xs text-accent-gold hover:underline"
            >
              + Add a rule
            </button>
          </div>
        </div>
      )}

      {/* Filtered-empty per-section state */}
      {!loading && !isError && total > 0 && filtered.length === 0 && (
        <p className="text-sm text-text-muted">
          No {filter === "time_budget" ? "budgets" : filter === "rule" ? "rules" : "custom guidelines"} yet.{" "}
          <button
            type="button"
            onClick={() =>
              openCreateModal(filter === "time_budget" ? "time_budget" : filter === "rule" ? "rule" : "generic")
            }
            className="text-accent-gold hover:underline"
          >
            + Add a {filter === "time_budget" ? "budget" : filter === "rule" ? "rule" : "custom guideline"}
          </button>
        </p>
      )}

      {/* Card list */}
      {!loading && !isError && filtered.length > 0 && (
        <div className="space-y-3">
          {filtered.map((g) => (
            <GuidelineCard
              key={g.id}
              guideline={g}
              onEdit={() => openEditModal(g)}
              onTogglePill={() => handleTogglePill(g)}
              onArchive={() => handleArchive(g)}
            />
          ))}
        </div>
      )}

      <GuidelineModal
        open={modal.open}
        mode={modal.mode}
        kind={modal.kind}
        initial={modal.initial}
        onClose={closeModal}
        onSave={handleSave}
      />
    </div>
  );
}
