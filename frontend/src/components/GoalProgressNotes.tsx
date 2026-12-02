import type { ReactElement } from "react";
import { currentLocalMonth, useGoalHistory } from "../hooks/useGoalHistory";
import { Button, EmptyState, LoadingText, Text } from "../ui";

export interface GoalProgressNotesProps {
  /** The selected goal; the feed includes every descendant goal's notes. */
  goalId: string;
}

const FELT = ["rough", "low", "okay", "good", "great"];

function feltWord(sentiment: number): string {
  const clamped = Math.min(5, Math.max(1, Math.round(sentiment)));
  return FELT[clamped - 1];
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
 * The Goals page's **Progress notes** section (#554): every progress note of the
 * goal and its descendants, newest first. Progress notes appear only here, never
 * in the History day panel. Reads the same goal-history query as `GoalHistory`
 * (the owner's current local month; the notes are not limited to the window).
 */
export function GoalProgressNotes({
  goalId,
}: GoalProgressNotesProps): ReactElement {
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
    <ul className="flex flex-col gap-3">
      {notes.map((note) => {
        const felt = `felt ${feltWord(note.sentiment)} · ${note.sentiment} of 5`;
        return (
          <li key={note.id} data-testid="goal-progress-note">
            <Text as="p" variant="muted">
              {noteDate(note.date)}
              {note.goal_id !== goalId ? ` · ${note.goal_name}` : ""}
            </Text>
            <Text as="p" variant="prose">
              {note.note}
            </Text>
            <Text as="p" variant="muted">
              {felt}
            </Text>
          </li>
        );
      })}
    </ul>
  );
}
