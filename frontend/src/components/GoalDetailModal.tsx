import { useGoalProgress } from "../hooks/useGoalProgress";
import type { GoalListViewItem } from "../viewComponents/GoalListView";
import { Button, LoadingText, Modal, SectionLabel, Text, cn } from "../ui";

interface Props {
  goal: GoalListViewItem;
  open: boolean;
  onClose: () => void;
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

/** A short user-local label (`Nov 17`) for a date-only ISO string. */
function formatMonthDay(iso: string): string {
  const parsed = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function moodClass(mood: number): string {
  if (mood >= 4) return "bg-accent-gold";
  if (mood === 3) return "bg-accent-gold-soft";
  return "bg-accent-red";
}

/**
 * A goal's read-only detail: its facts and every progress note a journal (or
 * the API) wrote against it, newest first. No edit, add or delete here.
 */
export function GoalDetailModal({ goal, open, onClose }: Props) {
  const progress = useGoalProgress(goal.id, open);
  const facts: string[] = [];
  if (goal.status) facts.push(goal.status.replace(/_/g, " "));
  if (goal.life_area) facts.push(goal.life_area);
  if (typeof goal.target_value === "number") {
    const unit = goal.target_unit ? ` ${goal.target_unit}` : "";
    facts.push(`${goal.current_value ?? 0} / ${goal.target_value}${unit}`);
  }
  if (goal.deadline) facts.push(`Target ${formatDate(goal.deadline)}`);

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="md"
      eyebrow="Goal"
      title={goal.name}
    >
      <div className="space-y-4" data-testid="goal-detail">
        <div className="space-y-1">
          {goal.description && (
            <Text as="p" variant="prose" className="whitespace-pre-line">
              {goal.description}
            </Text>
          )}
          {goal.why && (
            <Text as="p" variant="label" className="italic">
              — {goal.why}
            </Text>
          )}
          {facts.length > 0 && <Text variant="label">{facts.join(" · ")}</Text>}
        </div>

        <div className="border-t border-border-subtle pt-4">
          <SectionLabel className="mb-2 block">Progress</SectionLabel>
          {progress.isPending ? (
            <LoadingText />
          ) : progress.isError ? (
            <div className="space-y-2">
              <Text as="p" variant="dim">
                Couldn't load progress.
              </Text>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void progress.refetch()}
              >
                Try again
              </Button>
            </div>
          ) : progress.data.length === 0 ? (
            <Text as="p" variant="dim">
              No progress yet. Write about this goal in your journal and it will
              show up here.
            </Text>
          ) : (
            <ul>
              {progress.data.map((entry) => (
                <li
                  key={entry.id}
                  className="flex items-start gap-2 border-t border-border-subtle py-1.5 first:border-t-0"
                >
                  <span className="w-12 shrink-0 text-label text-text-dim">
                    {formatMonthDay(entry.date)}
                  </span>
                  <span
                    role="img"
                    aria-label={`Mood ${entry.sentiment} of 5`}
                    title={`Mood ${entry.sentiment} of 5`}
                    className={cn(
                      "mt-1.5 h-2 w-2 shrink-0 rounded-full",
                      moodClass(entry.sentiment),
                    )}
                  />
                  <span className="min-w-0 whitespace-pre-line text-body-sm text-text-primary">
                    {entry.note}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Modal>
  );
}
