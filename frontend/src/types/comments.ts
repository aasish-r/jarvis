export interface CommentAttachment {
  id: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
}

export interface Comment {
  id: string;
  task_id: string;
  body: string | null;
  source: "web" | "ai" | "telegram_reply" | "telegram_ai";
  ai_confidence: number | null;
  created_at: string;
  updated_at: string;
  attachments: CommentAttachment[];
}
