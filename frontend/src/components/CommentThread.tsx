import { useCallback, useEffect, useState } from "react";
import { listComments } from "../api/comments";
import type { Comment } from "../types/api";
import { CommentBubble } from "./CommentBubble";
import { CommentComposer } from "./CommentComposer";

interface Props {
  taskId: string;
}

export function CommentThread({ taskId }: Props) {
  const [comments, setComments] = useState<Comment[] | null>(null);

  const reload = useCallback(async () => {
    setComments(await listComments(taskId));
  }, [taskId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (comments === null) {
    return <div className="text-sm text-gray-500">Loading…</div>;
  }

  return (
    <div className="space-y-3">
      {comments.length === 0 ? (
        <div className="text-sm text-gray-500">
          No comments yet. Add notes, photos, or send a Telegram message about
          this task.
        </div>
      ) : (
        <div className="space-y-2">
          {comments.map((c) => (
            <CommentBubble key={c.id} comment={c} onChange={reload} />
          ))}
        </div>
      )}
      <CommentComposer taskId={taskId} onPosted={reload} />
    </div>
  );
}
