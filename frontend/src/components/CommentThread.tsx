import { useCallback, useEffect, useState } from "react";
import { listComments, type CommentParent } from "../api/comments";
import type { Comment } from "../types/comments";
import { Text } from "../ui";
import { CommentBubble } from "./CommentBubble";
import { CommentComposer } from "./CommentComposer";

interface Props {
  /** The comment collection to read and post to: a task or a note. */
  parent: CommentParent;
  /**
   * Called after a comment is posted, edited or deleted. Hosts use it to
   * refresh anything derived from the comment count (the note card chip),
   * because comment writes declare the `comments` effect, not the parent's.
   */
  onChanged?: () => void;
}

/**
 * The one comment thread, shared by the task detail and the note detail. The
 * parent union is the only difference between the two surfaces; bubbles, the
 * composer and the photo-attachment flow are the same code.
 */
export function CommentThread({ parent, onChanged }: Props) {
  const [comments, setComments] = useState<Comment[] | null>(null);
  const [failed, setFailed] = useState(false);
  // Key the fetch on the parent's identity, not the prop object: hosts may pass
  // an inline `{{ noteId }}` on every render, and re-fetching there would loop.
  const isNote = "noteId" in parent;
  const parentId = isNote ? parent.noteId : parent.taskId;

  const reload = useCallback(() => {
    let cancelled = false;
    const current: CommentParent = isNote
      ? { noteId: parentId }
      : { taskId: parentId };
    listComments(current)
      .then((next) => {
        if (cancelled) return;
        setComments(next);
        setFailed(false);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [isNote, parentId]);

  useEffect(() => reload(), [reload]);

  // Bubble/composer writes reload the thread and let the host refresh counts.
  const refresh = useCallback(() => {
    reload();
    onChanged?.();
  }, [reload, onChanged]);

  if (failed) {
    return (
      <Text variant="muted">Comments couldn’t load. Reopen to retry.</Text>
    );
  }

  if (comments === null) {
    return <Text variant="muted">Loading…</Text>;
  }

  const subject = isNote ? "note" : "task";

  return (
    <div className="space-y-3">
      {comments.length === 0 ? (
        <Text variant="muted">
          No comments yet. Add notes or photos about this {subject}.
        </Text>
      ) : (
        <div className="space-y-2">
          {comments.map((comment) => (
            <CommentBubble
              key={comment.id}
              comment={comment}
              onChange={refresh}
            />
          ))}
        </div>
      )}
      <CommentComposer parent={parent} onPosted={refresh} />
    </div>
  );
}
