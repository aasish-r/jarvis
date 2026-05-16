import { useEffect, useRef, useState } from "react";
import { viewUrl } from "../api/comments";

interface Props {
  attachmentId: string;
  onClose: () => void;
}

export function AttachmentLightbox({ attachmentId, onClose }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  // Fetch the signed URL with an unmount guard so we don't setState on
  // an unmounted component if the user closes the lightbox before the
  // request resolves.
  useEffect(() => {
    let alive = true;
    viewUrl(attachmentId).then((r) => {
      if (alive) setUrl(r.url);
    });
    return () => {
      alive = false;
    };
  }, [attachmentId]);

  // Escape closes the dialog.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Focus management: move focus into the dialog on open, restore the
  // previously focused element on unmount.
  useEffect(() => {
    const previousActive = document.activeElement as HTMLElement | null;
    // Prefer the explicit close button so screen readers announce a
    // meaningful action; fall back to the dialog itself.
    (closeBtnRef.current ?? dialogRef.current)?.focus();
    return () => {
      previousActive?.focus?.();
    };
  }, []);

  // Body scroll lock while the modal is open.
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  // Minimal focus trap: keep Tab/Shift+Tab cycling inside the dialog.
  function onKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "Tab") return;
    const root = dialogRef.current;
    if (!root) return;
    const focusable = root.querySelectorAll<HTMLElement>(
      'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length === 0) {
      e.preventDefault();
      root.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement as HTMLElement | null;
    if (e.shiftKey) {
      if (active === first || !root.contains(active)) {
        e.preventDefault();
        last.focus();
      }
    } else {
      if (active === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  return (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-label="Image preview"
      tabIndex={-1}
      className="fixed inset-0 bg-black/80 flex items-center justify-center z-50 outline-none"
      onClick={onClose}
      onKeyDown={onKeyDown}
    >
      <button
        ref={closeBtnRef}
        type="button"
        aria-label="Close image preview"
        onClick={(e) => {
          e.stopPropagation();
          onClose();
        }}
        className="absolute top-4 right-4 text-white text-2xl w-10 h-10 flex items-center justify-center rounded hover:bg-white/10"
      >
        &times;
      </button>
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
