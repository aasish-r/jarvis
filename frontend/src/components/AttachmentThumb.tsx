import { useEffect, useState } from "react";
import { viewUrl } from "../api/comments";
import type { CommentAttachment } from "../types/comments";

interface Props {
  attachment: CommentAttachment;
  onClick?: () => void;
}

export function AttachmentThumb({ attachment, onClick }: Props) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    viewUrl(attachment.id).then((r) => {
      if (alive) setUrl(r.url);
    });
    return () => {
      alive = false;
    };
  }, [attachment.id]);

  if (!url) {
    return <div className="w-20 h-20 bg-bg-chip animate-pulse rounded" />;
  }
  return (
    <button
      type="button"
      aria-label="Open attachment"
      onClick={onClick}
      className="w-20 h-20 rounded overflow-hidden border border-border-subtle hover:border-border-default"
    >
      <img src={url} alt="attachment" className="w-full h-full object-cover" />
    </button>
  );
}
