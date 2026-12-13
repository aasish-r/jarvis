import { useState } from "react";
import { deleteComment, updateComment } from "../api/comments";
import type { Comment } from "../types/comments";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";

interface Props {
  comment: Comment;
  onChange: () => void;
}

function relativeTime(iso: string): string {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

const SOURCE_LABEL: Record<Comment["source"], string> = {
  web: "web",
  ai: "ai",
  telegram_reply: "telegram",
  telegram_ai: "telegram (ai)",
};

export function CommentBubble({ comment, onChange }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(comment.body ?? "");
  const [openId, setOpenId] = useState<string | null>(null);
  const editable = comment.source === "web";

  async function save() {
    await updateComment(comment.id, draft);
    setEditing(false);
    onChange();
  }
  async function remove() {
    if (!confirm("Delete this comment?")) return;
    await deleteComment(comment.id);
    onChange();
  }

  return (
    <div className="border border-border-default rounded p-3 group">
      <div className="flex items-center gap-2 text-xs text-text-muted mb-2">
        <span>{relativeTime(comment.created_at)}</span>
        <span>·</span>
        <span>{SOURCE_LABEL[comment.source]}</span>
        {comment.ai_confidence !== null && (
          <span className="ml-1 px-1 rounded bg-accent-gold-pale text-accent-umber">
            ai {Math.round(comment.ai_confidence * 100)}%
          </span>
        )}
        <div className="ml-auto opacity-0 group-hover:opacity-100 flex gap-2">
          {editable && !editing && (
            <button onClick={() => setEditing(true)} className="text-xs">
              Edit
            </button>
          )}
          <button onClick={remove} className="text-xs text-accent-red">
            Delete
          </button>
        </div>
      </div>

      {editing ? (
        <div className="space-y-2">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            className="w-full border rounded p-2 text-sm"
            rows={3}
          />
          <div className="flex gap-2">
            <button
              onClick={save}
              className="text-xs bg-text-primary text-bg-page px-3 py-1 rounded"
            >
              Save
            </button>
            <button
              onClick={() => {
                setEditing(false);
                setDraft(comment.body ?? "");
              }}
              className="text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        comment.body && (
          <div className="text-sm whitespace-pre-wrap">{comment.body}</div>
        )
      )}

      {comment.attachments.length > 0 && (
        <div className="flex gap-2 mt-2 flex-wrap">
          {comment.attachments.map((a) => (
            <AttachmentThumb
              key={a.id}
              attachment={a}
              onClick={() => setOpenId(a.id)}
            />
          ))}
        </div>
      )}

      {openId && (
        <AttachmentLightbox
          attachmentId={openId}
          onClose={() => setOpenId(null)}
        />
      )}
    </div>
  );
}
