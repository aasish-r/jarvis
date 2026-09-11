import { useEffect, useRef, useState } from "react";
import { useConversation } from "../hooks/useConversation";
import type { ViewReference } from "../types/api";
import { ViewPanel } from "./ViewPanel";
import { ViewReferenceChip } from "./ViewReferenceChip";

export function AssistantConversation() {
  const {
    conversation,
    loading,
    pendingUser,
    streamingText,
    thinking,
    error,
    isStreaming,
    liveViews = [],
    activeView,
    selectView,
    closeView,
    send,
    clear,
  } = useConversation();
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
    <div className="flex flex-col">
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

      <div className="space-y-4" data-testid="conversation-transcript">
        {loading && <p className="text-sm text-text-dim">Loading…</p>}
        {showEmptyState && (
          <p className="text-sm text-text-dim">Ask me anything.</p>
        )}

        {messages.map((message) => (
          <MessageBubble
            key={message.id}
            role={message.role}
            content={message.content}
            viewReferences={message.view_references}
            onOpenView={selectView}
          />
        ))}

        {pendingUser && <MessageBubble role="user" content={pendingUser} />}

        {isStreaming && (
          <>
            <MessageBubble
              role="assistant"
              content={streamingText}
              thinking={thinking && streamingText.length === 0}
            />
            {liveViews.length > 0 && (
              <ViewReferenceList views={liveViews} onOpenView={selectView} />
            )}
          </>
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

      {activeView && <ViewPanel view={activeView} onClose={closeView} />}
    </div>
  );
}

function ViewReferenceList({
  views,
  onOpenView,
}: {
  views: ViewReference[];
  onOpenView: (view: ViewReference) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {views.map((view, index) => (
        <ViewReferenceChip
          key={`${view.component_id}-${index}`}
          view={view}
          onOpen={onOpenView}
        />
      ))}
    </div>
  );
}

function MessageBubble({
  role,
  content,
  thinking,
  viewReferences,
  onOpenView,
}: {
  role: "user" | "assistant";
  content: string;
  thinking?: boolean;
  viewReferences?: ViewReference[];
  onOpenView?: (view: ViewReference) => void;
}) {
  const isUser = role === "user";
  const views = viewReferences ?? [];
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
      {views.length > 0 && onOpenView && (
        <div className="mt-2 max-w-[80%]">
          <ViewReferenceList views={views} onOpenView={onOpenView} />
        </div>
      )}
    </div>
  );
}
