import { useState } from "react";
import type {
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/learnings";
import { useLearnings } from "./useLearnings";

/**
 * Page orchestration for the Learnings surface: owns the create-panel toggle
 * and binds the shared learnings store's writes to the selected learning.
 */
export function useLearningsPage() {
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

  function addEvidenceToSelected(payload: LearningEvidenceCreate) {
    if (!selected) return Promise.reject(new Error("No learning selected."));
    return addEvidence({ learningId: selected.id, payload });
  }

  function updateSelected(patch: LearningPatch) {
    if (!selected) return Promise.reject(new Error("No learning selected."));
    return update({ id: selected.id, patch });
  }

  async function archiveSelected() {
    if (!selected) return;
    await archive(selected.id);
    setSelectedId(null);
  }

  return {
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
    openCreate: () => setCreateOpen(true),
    toggleCreate: () => setCreateOpen((open) => !open),
    closeCreate: () => setCreateOpen(false),
    handleCreate,
    addEvidenceToSelected,
    updateSelected,
    archiveSelected,
  };
}
