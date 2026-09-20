import { useState, type FormEvent } from "react";
import type { LearningDetail, LearningPatch } from "../types/learnings";

interface UseLearningDetailPanelArgs {
  learning: LearningDetail;
  onUpdate: (patch: LearningPatch) => Promise<unknown>;
  onArchive: () => Promise<void>;
}

/**
 * The edit / archive state machine for the selected-learning detail panel.
 * The panel is remounted with a `key` when the selection changes, so drafts
 * reset by remount rather than by an effect.
 */
export function useLearningDetailPanel({
  learning,
  onUpdate,
  onArchive,
}: UseLearningDetailPanelArgs) {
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

  function toggleEdit() {
    setEditOpen((open) => {
      if (open) setDraft(learningToDraft(learning));
      return !open;
    });
    setError(null);
  }

  function cancelEdit() {
    setDraft(learningToDraft(learning));
    setEditOpen(false);
    setError(null);
  }

  async function handleArchive() {
    try {
      await onArchive();
    } catch {
      setError("Could not archive learning.");
    }
  }

  return {
    editOpen,
    draft,
    setDraft,
    error,
    handleSave,
    toggleEdit,
    cancelEdit,
    handleArchive,
  };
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
