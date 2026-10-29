import type { Comment } from "../types/comments";
import api from "./client";

/**
 * A comment parent is either a task or a note. Comments are the same object on
 * both surfaces — only the collection path differs — so the shared thread,
 * composer and photo-attachment flow take this union instead of a task id.
 */
export type CommentParent = { taskId: string } | { noteId: string };

function commentsPath(parent: CommentParent): string {
  // The API client prepends `/api`. The comments router owns both collections:
  // `/api/tasks/{id}/comments` and `/api/comments/notes/{id}/comments`.
  return "taskId" in parent
    ? `/tasks/${parent.taskId}/comments`
    : `/comments/notes/${parent.noteId}/comments`;
}

export async function listComments(parent: CommentParent): Promise<Comment[]> {
  const res = await api.get<Comment[]>(commentsPath(parent));
  return res.data;
}

export async function createComment(
  parent: CommentParent,
  body: string | null,
  attachmentIds: string[],
): Promise<Comment> {
  const res = await api.post<Comment>(commentsPath(parent), {
    body,
    attachment_ids: attachmentIds,
  });
  return res.data;
}

export async function updateComment(
  commentId: string,
  body: string,
): Promise<Comment> {
  const res = await api.patch<Comment>(`/comments/${commentId}`, { body });
  return res.data;
}

export async function deleteComment(commentId: string): Promise<void> {
  await api.delete(`/comments/${commentId}`);
}

export interface SignUpload {
  attachment_id: string;
  upload_url: string;
  gcs_object: string;
  expires_at: string;
}

export async function signUpload(
  filename: string,
  mimeType: string,
  sizeBytes: number,
): Promise<SignUpload> {
  const res = await api.post<SignUpload>(`/comments/attachments/sign-upload`, {
    filename,
    mime_type: mimeType,
    size_bytes: sizeBytes,
  });
  return res.data;
}

export async function finalizeAttachment(attachmentId: string): Promise<void> {
  await api.post(`/comments/attachments/${attachmentId}/finalize`);
}

export async function viewUrl(
  attachmentId: string,
): Promise<{ url: string; expires_at: string }> {
  const res = await api.get<{ url: string; expires_at: string }>(
    `/comments/attachments/${attachmentId}/view-url`,
  );
  return res.data;
}

export function uploadFileToGcs(
  url: string,
  file: File,
  onProgress?: (pct: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url, true);
    xhr.setRequestHeader("Content-Type", file.type);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress((e.loaded / e.total) * 100);
      }
    };
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new Error(`Upload failed: ${xhr.status}`));
    xhr.onerror = () => reject(new Error("Upload network error"));
    xhr.send(file);
  });
}
