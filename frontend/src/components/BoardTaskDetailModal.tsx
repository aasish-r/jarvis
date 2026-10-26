import { useQuery } from "@tanstack/react-query";
import { getTask } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";
import { Button, LoadingText, Modal, Text } from "../ui";
import { TaskDetailModal } from "./TaskDetailModal";

interface Props {
  taskId: string;
  onClose: () => void;
  /**
   * Fires after any task write the editor made (status move, reschedule, edit),
   * including writes that leave the editor open. The board uses it to know the
   * card changed, so closing can ask the coach to re-read.
   */
  onChanged?: () => void;
}

/** `TaskDetailModal` always needs an update hook; the board may not care. */
const ignoreUpdate = () => {};

/**
 * The board card's detail view.
 *
 * A board card is a Task summary, so this fetches the full record (the same
 * read the Tasks workspace opens) and hands it to the one task detail editor.
 * Claiming the task id as a query key means every task write's `tasks` Effect
 * invalidates it, so the editor and the board behind it stay in step without
 * either surface wiring a refetch.
 */
export function BoardTaskDetailModal({ taskId, onClose, onChanged }: Props) {
  const { data: task, isError } = useQuery({
    queryKey: queryKeys.tasks.detail(taskId),
    queryFn: () => getTask(taskId),
    retry: false,
  });

  if (task) {
    return (
      <TaskDetailModal
        task={task}
        onClose={onClose}
        onUpdate={onChanged ?? ignoreUpdate}
      />
    );
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="sm"
      ariaLabel="Task details"
      title={isError ? "Couldn't open this task" : "Opening task…"}
    >
      {isError ? (
        <div className="space-y-3">
          <Text variant="body">
            It may have been deleted or moved. The board will catch up on its
            own.
          </Text>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      ) : (
        <LoadingText />
      )}
    </Modal>
  );
}
