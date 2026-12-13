import { useGoalDelete } from "../hooks/useGoalDelete";
import { Button } from "../ui";

/**
 * Delete on a goal (#576), the same on the Goals page, the Workspace and the
 * Pane: a soft delete, an Undo toast and no confirmation. `onRemoved` fires at
 * once so the host can hide the row; `onRestored` fires when Undo succeeds, and
 * so does `onRemoved`'s counterpart `onFailed` if the server refuses.
 */
export function GoalDeleteButton({
  goal,
  onRemoved,
  onRestored,
  onChanged,
  testId,
}: {
  goal: { id: string; name: string };
  onRemoved?: () => void;
  onRestored?: () => void;
  onChanged?: () => void;
  testId?: string;
}) {
  const { removeGoal } = useGoalDelete(onChanged);
  return (
    <Button
      variant="danger-text"
      size="sm"
      data-testid={testId}
      onClick={() => {
        onRemoved?.();
        void removeGoal(goal, { onRestored }).then((deleted) => {
          if (!deleted) onRestored?.();
        });
      }}
    >
      Delete
    </Button>
  );
}
