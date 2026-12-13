import type { ReactElement } from "react";
import { currentLocalMonth, useGoalHistory } from "../hooks/useGoalHistory";
import { useGoalDelete } from "../hooks/useGoalDelete";
import { Button, EmptyState, LoadingText, Text } from "../ui";
import { ExpandableNotes } from "./ExpandableNotes";

export interface GoalProgressNotesProps {
  /** The selected goal; the feed includes every descendant goal's notes. */
  goalId: string;
}

function noteDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/**
 * The Goals page's **Progress notes** section (#554): the progress notes of the
 * goal and its descendants, newest first. The latest 3 show; "N earlier notes"
 * expands the rest in place (#576). Each note has Delete (Undo toast, no
 * confirmation); a note carries no mood. Progress notes appear only here, never
 * in the History day panel. Reads the same goal-history query as `GoalHistory`
 * (the owner's current local month; the notes are not limited to the window).
 */
export function GoalProgressNotes({
  goalId,
}: GoalProgressNotesProps): ReactElement {
  const { removeNote } = useGoalDelete();
  const { data, isPending, isError, refetch } = useGoalHistory(
    goalId,
    currentLocalMonth(),
  );
  if (isPending) return <LoadingText />;
  if (isError && !data)
    return (
      <div className="space-y-2" role="alert">
        <Text as="p" variant="dim">
          Couldn't load progress notes.
        </Text>
        <Button variant="ghost" size="sm" onClick={() => void refetch()}>
          Try again
        </Button>
      </div>
    );
  const notes = [...(data?.notes ?? [])].sort((a, b) =>
    a.date < b.date ? 1 : a.date > b.date ? -1 : 0,
  );
  if (notes.length === 0)
    return <EmptyState>No progress notes yet.</EmptyState>;
  return (
    <ExpandableNotes
      items={notes}
      renderItem={(note) => (
        <div data-testid="goal-progress-note">
          <div className="flex items-center justify-between gap-2">
            <Text as="p" variant="muted">
              {noteDate(note.date)}
              {note.goal_id !== goalId ? ` · ${note.goal_name}` : ""}
            </Text>
            <Button
              variant="danger-text"
              size="sm"
              aria-label={`Delete note from ${noteDate(note.date)}`}
              onClick={() => void removeNote(note)}
            >
              Delete
            </Button>
          </div>
          <Text as="p" variant="prose">
            {note.note}
          </Text>
        </div>
      )}
    />
  );
}
