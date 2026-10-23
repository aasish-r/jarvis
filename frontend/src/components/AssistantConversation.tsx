import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import type { ConversationAction } from "../types/conversation";
import {
  Button,
  EmptyState,
  Heading,
  LoadingText,
  Text,
  Textarea,
} from "../ui";
import { useConversationSpine } from "./useConversationSpine";
import { CoachBubble } from "./CoachBubble";
import { useBoardCoachChannel } from "./BoardCoachContext";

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
  const navigate = useNavigate();
  const location = useLocation();
  // The board coach's ambient line. It is client-only and ephemeral: it lives
  // in the provider's memory, never in `conversation.messages`.
  const coachChannel = useBoardCoachChannel();

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [
    conversation,
    pendingUser,
    streamingText,
    thinking,
    coachChannel.ambientLine,
  ]);

  /**
   * Clearing ends the current line of thought, so the Side Panel returns to
   * idle with it. A Workspace is the expanded Side Panel and lives on a module
   * route, so going home is what closes it; the root route renders the (now
   * empty) Panel Set.
   */
  async function handleClear() {
    await clear();
    if (location.pathname !== "/") navigate("/");
  }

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
        <Heading variant="hero">Jarvis</Heading>
        <Button
          variant="text"
          size="sm"
          onClick={() => void handleClear()}
          disabled={isStreaming}
        >
          Clear
        </Button>
      </div>

      <div
        className="min-h-0 flex-1 space-y-4 overflow-y-auto"
        data-testid="conversation-transcript"
      >
        {loading && <LoadingText />}
        {showEmptyState && <EmptyState>Ask me anything.</EmptyState>}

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

        {error && (
          <Text as="p" variant="body" className="text-accent-red">
            {error}
          </Text>
        )}

        {coachChannel.ambientLine ? (
          <CoachBubble
            line={coachChannel.ambientLine}
            onReply={() =>
              void coachChannel.replyInChat(coachChannel.ambientLine ?? "")
            }
            onDismiss={() => coachChannel.setAmbientLine(null)}
          />
        ) : null}

        <div ref={bottomRef} />
      </div>

      <div className="mt-6 flex items-end gap-2">
        <Textarea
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
          className="flex-1"
        />
        <Button
          onClick={() => void handleSend()}
          disabled={isStreaming || draft.trim().length === 0}
        >
          Send
        </Button>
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
          <Button
            key={action.id}
            type="button"
            variant="ghost"
            size="sm"
            data-testid="undo-action"
            disabled={pendingId !== null}
            onClick={() => {
              setPendingId(action.id);
              void onUndo(action.id).finally(() => setPendingId(null));
            }}
          >
            Undo {action.label.toLowerCase()}
          </Button>
        ) : (
          <Text key={action.id} variant="label">
            {action.status === "undone"
              ? `${action.label} undone`
              : `${action.label} applied`}
          </Text>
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
        {thinking ? <Text variant="dim">Thinking…</Text> : content}
      </div>
      {actions && actions.length > 0 && onUndo && (
        <div className="max-w-[80%]">
          <ActionList actions={actions} onUndo={onUndo} />
        </div>
      )}
    </div>
  );
}
