import { useRef, useState } from "react";
import { AxiosError } from "axios";
import {
  createComment,
  finalizeAttachment,
  signUpload,
  uploadFileToGcs,
} from "../api/comments";

interface Props {
  taskId: string;
  onPosted: () => void;
}

interface UploadItem {
  localId: string;
  file: File;
  progress: number;
  attachmentId?: string;
  status: "uploading" | "done" | "error";
  error?: string;
}

function uploadErrorMessage(e: unknown): string {
  // Backend returns {detail: "..."} on HTTPException; the GCS PUT path raises
  // generic Errors. Surface whichever string is most informative so a user
  // who sees "Image upload failed" doesn't have to open devtools to learn why.
  if (e instanceof AxiosError) {
    const detail = (e.response?.data as { detail?: unknown } | undefined)
      ?.detail;
    if (typeof detail === "string" && detail) return detail;
    if (e.response?.status) return `Upload failed (${e.response.status})`;
  }
  if (e instanceof Error && e.message) return e.message;
  return "Upload failed";
}

export function CommentComposer({ taskId, onPosted }: Props) {
  const [body, setBody] = useState("");
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [posting, setPosting] = useState(false);
  const [topError, setTopError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const inFlight = uploads.some((u) => u.status === "uploading");
  const canSend =
    !posting &&
    !inFlight &&
    (body.trim().length > 0 || uploads.some((u) => u.status === "done"));

  function addFiles(files: FileList | File[]) {
    const arr = Array.from(files);
    const items: UploadItem[] = arr.map((f) => ({
      localId: Math.random().toString(36).slice(2),
      file: f,
      progress: 0,
      status: "uploading",
    }));
    setTopError(null);
    setUploads((prev) => [...prev, ...items]);
    items.forEach((it) => uploadOne(it));
  }

  async function uploadOne(item: UploadItem) {
    try {
      const sig = await signUpload(
        item.file.name,
        item.file.type,
        item.file.size,
      );
      await uploadFileToGcs(sig.upload_url, item.file, (pct) =>
        setUploads((prev) =>
          prev.map((u) =>
            u.localId === item.localId ? { ...u, progress: pct } : u,
          ),
        ),
      );
      await finalizeAttachment(sig.attachment_id);
      setUploads((prev) =>
        prev.map((u) =>
          u.localId === item.localId
            ? {
                ...u,
                attachmentId: sig.attachment_id,
                status: "done",
                progress: 100,
              }
            : u,
        ),
      );
    } catch (e) {
      const msg = uploadErrorMessage(e);
      setUploads((prev) =>
        prev.map((u) =>
          u.localId === item.localId
            ? { ...u, status: "error", error: msg }
            : u,
        ),
      );
      setTopError(msg);
    }
  }

  async function send() {
    setPosting(true);
    try {
      const ids = uploads
        .filter((u) => u.status === "done" && u.attachmentId)
        .map((u) => u.attachmentId!);
      await createComment(taskId, body.trim() || null, ids);
      setBody("");
      setUploads([]);
      onPosted();
    } finally {
      setPosting(false);
    }
  }

  function onPaste(e: React.ClipboardEvent<HTMLTextAreaElement>) {
    const files: File[] = [];
    for (const item of e.clipboardData.items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length > 0) {
      e.preventDefault();
      addFiles(files);
    }
  }

  function onDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    if (e.dataTransfer.files.length > 0) addFiles(e.dataTransfer.files);
  }

  return (
    <div
      className="border rounded p-2 space-y-2"
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDrop}
    >
      <textarea
        value={body}
        onChange={(e) => setBody(e.target.value)}
        onPaste={onPaste}
        placeholder="Add a comment…"
        className="w-full text-sm border rounded p-2 resize-none"
        rows={2}
      />
      {topError && (
        <div
          role="alert"
          className="text-xs text-accent-red bg-danger-bg border border-accent-red/20 rounded px-2 py-1"
        >
          Image upload failed: {topError}
        </div>
      )}
      {uploads.length > 0 && (
        <div className="flex gap-2 flex-wrap">
          {uploads.map((u) => (
            <div
              key={u.localId}
              className="text-xs flex flex-col items-center w-20"
            >
              <div className="w-20 h-20 bg-bg-chip rounded flex items-center justify-center">
                {u.status === "uploading" && (
                  <span>{Math.round(u.progress)}%</span>
                )}
                {u.status === "done" && <span>✓</span>}
                {u.status === "error" && (
                  <button
                    onClick={() => uploadOne(u)}
                    className="text-accent-red"
                  >
                    retry
                  </button>
                )}
              </div>
              <span className="truncate w-20">{u.file.name}</span>
              {u.status === "error" && u.error && (
                <span className="truncate w-20 text-accent-red" title={u.error}>
                  {u.error}
                </span>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2">
        <input
          ref={fileRef}
          data-testid="file-input"
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => e.target.files && addFiles(e.target.files)}
        />
        <button
          type="button"
          aria-label="Attach file"
          onClick={() => fileRef.current?.click()}
          className="text-xs"
        >
          📎 Attach
        </button>
        <button
          type="button"
          onClick={send}
          disabled={!canSend}
          className="ml-auto bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
        >
          Send
        </button>
      </div>
    </div>
  );
}
