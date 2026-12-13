import { useQueryClient } from "@tanstack/react-query";
import {
  deleteGoal,
  deleteGoalProgress,
  restoreGoal,
  restoreGoalProgress,
} from "../api/goals";
import { queryKeys } from "../lib/queryKeys";
import { useToast } from "../ui";

/**
 * Delete a goal or one progress note (#576): soft delete, no confirmation, an
 * Undo toast. Every Goals surface (the page, the Workspace, the Pane) deletes
 * through this one hook, so they behave the same. A failed delete or Undo says
 * so plainly and leaves the item where it was.
 */
export function useGoalDelete(onChanged?: () => void) {
  const queryClient = useQueryClient();
  const toast = useToast();

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.goals() });
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    void queryClient.invalidateQueries({
      queryKey: queryKeys.progress.goalHistory(),
    });
    onChanged?.();
  };

  /** Resolves true when the goal was deleted; `onRestored` runs after a good Undo. */
  async function removeGoal(
    goal: { id: string; name: string },
    options: { onRestored?: () => void } = {},
  ): Promise<boolean> {
    try {
      await deleteGoal(goal.id);
    } catch {
      toast({
        tone: "danger",
        message: `Couldn’t delete ${goal.name}. It is still here.`,
      });
      return false;
    }
    refresh();
    toast({
      message: `Deleted ${goal.name}.`,
      actionLabel: "Undo",
      onAction: () => {
        restoreGoal(goal.id)
          .then(() => options.onRestored?.())
          .catch(() =>
            toast({
              tone: "danger",
              message: `Couldn’t bring ${goal.name} back. Try again.`,
            }),
          )
          .finally(refresh);
      },
    });
    return true;
  }

  async function removeNote(note: { id: string; goal_id: string }) {
    try {
      await deleteGoalProgress(note.goal_id, note.id);
    } catch {
      toast({
        tone: "danger",
        message: "Couldn’t delete that note. It is still here.",
      });
      return;
    }
    refresh();
    toast({
      message: "Deleted the note.",
      actionLabel: "Undo",
      onAction: () => {
        restoreGoalProgress(note.goal_id, note.id)
          .catch(() =>
            toast({
              tone: "danger",
              message: "Couldn’t bring the note back. Try again.",
            }),
          )
          .finally(refresh);
      },
    });
  }

  return { removeGoal, removeNote };
}
