import { useRef, useState } from "react";
import {
  createComment,
  finalizeAttachment,
  signUpload,
  uploadFileToGcs,
  type CommentParent,
} from "../api/comments";
import { apiErrorOf } from "../api/errors";
import { Button, Card, Input, Text, Textarea } from "../ui";

interface Props {
  /** The comment collection to post to: a task or a note. */
  parent: CommentParent;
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
  // The axios seam normalizes the backend's `{detail: "..."}` envelope; the
  // GCS PUT path raises generic Errors. Surface whichever string is most
  // informative so a user who sees "Image upload failed" doesn't have to open
  // devtools to learn why.
  const apiError = apiErrorOf(e);
  if (apiError.kind === "http") {
    if (apiError.serverMessage) return apiError.message;
    if (apiError.status) return `Upload failed (${apiError.status})`;
  }
  if (e instanceof Error && e.message) return e.message;
  return "Upload failed";
}

export function CommentComposer({ parent, onPosted }: Props) {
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
      await createComment(parent, body.trim() || null, ids);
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
    <Card
      variant="subtle"
      padding="sm"
      className="space-y-2"
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDrop}
    >
      <Textarea
        value={body}
        onChange={(e) => setBody(e.target.value)}
        onPaste={onPaste}
        placeholder="Add a comment…"
        aria-label="Comment"
        rows={2}
      />
      {topError && (
        <div
          role="alert"
          className="rounded-md border border-accent-red/20 bg-danger-bg px-2 py-1"
        >
          <Text variant="label" className="text-accent-red">
            Image upload failed: {topError}
          </Text>
        </div>
      )}
      {uploads.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {uploads.map((u) => (
            <div
              key={u.localId}
              className="flex w-20 flex-col items-center gap-1"
            >
              <div className="flex h-20 w-20 items-center justify-center rounded-md bg-bg-chip">
                {u.status === "uploading" && (
                  <Text variant="label">{Math.round(u.progress)}%</Text>
                )}
                {u.status === "done" && <Text variant="label">✓</Text>}
                {u.status === "error" && (
                  <Button
                    variant="danger-text"
                    size="sm"
                    onClick={() => void uploadOne(u)}
                  >
                    Retry
                  </Button>
                )}
              </div>
              <Text variant="label" className="w-20 truncate">
                {u.file.name}
              </Text>
              {u.status === "error" && u.error && (
                <Text
                  variant="label"
                  className="w-20 truncate text-accent-red"
                  title={u.error}
                >
                  {u.error}
                </Text>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2">
        <Input
          ref={fileRef}
          data-testid="file-input"
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => e.target.files && addFiles(e.target.files)}
        />
        <Button
          variant="ghost"
          size="sm"
          aria-label="Attach file"
          leftIcon={<span aria-hidden="true">📎</span>}
          onClick={() => fileRef.current?.click()}
        >
          Attach
        </Button>
        <Button
          size="sm"
          className="ml-auto"
          onClick={() => void send()}
          disabled={!canSend}
        >
          Send
        </Button>
      </div>
    </Card>
  );
}
