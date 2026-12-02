import type { ReactElement } from "react";
import { useQuery } from "@tanstack/react-query";
import { getGoalHistory } from "../api/progress";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import { EmptyState, LoadingText, Text } from "../ui";

export interface GoalProgressNotesProps {
  /** The selected goal; the feed includes every descendant goal's notes. */
  goalId: string;
}

/**
 * The same query `GoalHistory` mounts for the owner's current local month (same
 * key, so one request per goal and month). Files that export components may not
 * export helpers, hence the small private copy.
 */
function useCurrentMonthHistory(goalId: string) {
  const today = todayLocalIso();
  const month = today.slice(0, 7);
  const [year, mon] = month.split("-").map(Number);
  const start = `${month}-01`;
  const end = formatLocalDate(new Date(year, mon, 0));
  return useQuery({
    queryKey: queryKeys.progress.goalHistory(goalId, month),
    queryFn: () => getGoalHistory({ goalId, start, end }),
  });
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
  const { data, isPending } = useCurrentMonthHistory(goalId);
  if (isPending) return <LoadingText />;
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
