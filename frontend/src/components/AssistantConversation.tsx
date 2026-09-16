import { useEffect, useRef, useState } from "react";
import type { ConversationAction } from "../types/conversation";
import { useConversationSpine } from "./useConversationSpine";

export function AssistantConversation() {
  const {
    conversation,
    loading,
    pendingUser,
    streamingText,
    thinking,
    error,
    isStreaming,
    send,
    clear,
    undoAction,
  } = useConversationSpine();
  const [draft, setDraft] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [conversation, pendingUser, streamingText, thinking]);

  async function handleSend() {
    const message = draft.trim();
    if (!message || isStreaming) return;
    setDraft("");
    await send(message);
  }

  const messages = conversation?.messages ?? [];
  const showEmptyState = !loading && messages.length === 0 && !pendingUser;

  return (
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="font-serif text-2xl text-text-primary">Jarvis</h1>
          <button
            onClick={() => clear()}
            disabled={isStreaming}
            className="text-xs text-text-dim hover:text-text-primary disabled:opacity-40"
          >
            Clear
          </button>
        </div>

        <div
          className="min-h-0 flex-1 space-y-4 overflow-y-auto"
          data-testid="conversation-transcript"
        >
          {loading && <p className="text-sm text-text-dim">Loading…</p>}
          {showEmptyState && (
            <p className="text-sm text-text-dim">Ask me anything.</p>
          )}

          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              role={message.role}
              content={message.content}
              actions={message.actions}
              onUndo={undoAction}
            />
          ))}

          {pendingUser && <MessageBubble role="user" content={pendingUser} />}

          {isStreaming && (
            <MessageBubble
              role="assistant"
              content={streamingText}
              thinking={thinking && streamingText.length === 0}
            />
          )}

          {error && <p className="text-sm text-accent-red">{error}</p>}
          <div ref={bottomRef} />
        </div>

        <div className="mt-6 flex items-end gap-2">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            rows={1}
            placeholder="Message Jarvis…"
            aria-label="Message Jarvis"
            className="flex-1 resize-none rounded-md border border-border-default bg-bg-card px-3 py-2 text-sm text-text-primary outline-none focus:border-border-focus"
          />
          <button
            onClick={() => void handleSend()}
            disabled={isStreaming || draft.trim().length === 0}
            className="rounded-md bg-bg-button-primary px-4 py-2 text-sm text-text-oncard-dark transition-colors hover:bg-bg-button-primary-hover disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </div>
  );
}

function ActionList({
  actions,
  onUndo,
}: {
  actions: ConversationAction[];
  onUndo: (actionId: string) => Promise<void>;
}) {
  const [pendingId, setPendingId] = useState<string | null>(null);
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {actions.map((action) =>
        action.undoable ? (
          <button
            key={action.id}
            type="button"
            data-testid="undo-action"
            disabled={pendingId !== null}
            onClick={() => {
              setPendingId(action.id);
              void onUndo(action.id).finally(() => setPendingId(null));
            }}
            className="rounded-md border border-border-default bg-bg-card px-3 py-1 text-xs text-text-secondary transition-colors hover:border-border-focus hover:text-text-primary disabled:opacity-40"
          >
            Undo {action.label.toLowerCase()}
          </button>
        ) : (
          <span key={action.id} className="text-label text-text-dim">
            {action.status === "undone"
              ? `${action.label} undone`
              : `${action.label} applied`}
          </span>
        ),
      )}
    </div>
  );
}

function MessageBubble({
  role,
  content,
  thinking,
  actions,
  onUndo,
}: {
  role: "user" | "assistant";
  content: string;
  thinking?: boolean;
  actions?: ConversationAction[];
  onUndo?: (actionId: string) => Promise<void>;
}) {
  const isUser = role === "user";
  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      <div
        className={`max-w-[80%] whitespace-pre-wrap rounded-lg px-4 py-2 text-sm ${
          isUser
            ? "bg-bg-button-primary text-text-oncard-dark"
            : "border border-border-subtle bg-bg-card text-text-primary"
        }`}
      >
        {thinking ? <span className="text-text-dim">Thinking…</span> : content}
      </div>
      {actions && actions.length > 0 && onUndo && (
        <div className="max-w-[80%]">
          <ActionList actions={actions} onUndo={onUndo} />
        </div>
      )}
    </div>
  );
}
