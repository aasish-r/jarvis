export interface ConversationAction {
  id: string;
  capability_name: string;
  label: string;
  status: "applied" | "undone" | string;
  undoable: boolean;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  view_references?: ViewReference[];
  actions?: ConversationAction[];
  created_at: string;
}

export interface ViewReference {
  component_id: string;
  title: string;
  params: Record<string, unknown>;
}

export interface InvokeActionResult {
  status: "executed" | "pending" | string;
  pending_action_id?: string | null;
  message_id?: string | null;
  views?: ViewReference[];
  output?: Record<string, unknown> | null;
  message?: string;
  /**
   * The trust action id an ambient board write returns so the surface owns Undo
   * (no assistant marker message is appended). Absent on non-ambient actions,
   * which still append their message.
   */
  action_id?: string | null;
}

export interface Conversation {
  id: string;
  status: string;
  messages: ConversationMessage[];
}

export type ConversationEvent =
  | { type: "thinking" }
  | { type: "token"; text: string }
  | { type: "reset" }
  | { type: "view"; view: ViewReference }
  | { type: "confirmation"; view: ViewReference; pending_action_id: string }
  | { type: "data_changed"; effects: string[] }
  | { type: "done"; message_id: string }
  | { type: "error"; message: string };
