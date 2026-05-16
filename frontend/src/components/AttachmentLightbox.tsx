import { useEffect, useState } from "react";
import { viewUrl } from "../api/comments";

interface Props {
  attachmentId: string;
  onClose: () => void;
}

export function AttachmentLightbox({ attachmentId, onClose }: Props) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    viewUrl(attachmentId).then((r) => setUrl(r.url));
  }, [attachmentId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 bg-black/80 flex items-center justify-center z-50"
      onClick={onClose}
    >
      {url ? (
        <img
          src={url}
          alt="attachment"
          className="max-w-[90vw] max-h-[90vh] object-contain"
          onClick={(e) => e.stopPropagation()}
        />
      ) : (
        <div className="text-white">Loading…</div>
      )}
    </div>
  );
}
