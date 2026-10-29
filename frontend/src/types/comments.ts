export interface CommentAttachment {
  id: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
}

export interface Comment {
  id: string;
  /** Exactly one parent id is set: a task comment carries `task_id`, a note
   * comment carries `note_id`. */
  task_id: string | null;
  note_id?: string | null;
  body: string | null;
  source: "web" | "ai" | "telegram_reply" | "telegram_ai";
  ai_confidence: number | null;
  created_at: string;
  updated_at: string;
  attachments: CommentAttachment[];
}
