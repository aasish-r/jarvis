import { useEffect, useRef, useState } from "react";
import { useConversation } from "../hooks/useConversation";
import type { ConversationAction, ViewReference } from "../types/conversation";
import { ViewPanel } from "./ViewPanel";
import { ViewReferenceChip } from "./ViewReferenceChip";
import {
  CONFIRMATION_COMPONENT_ID,
  ViewActionsProvider,
  ViewComponentHost,
} from "../viewComponents";

function isConfirmation(view: ViewReference): boolean {
  return view.component_id === CONFIRMATION_COMPONENT_ID;
}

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
    liveConfirmations = [],
    activeView,
    selectView,
    closeView,
    send,
    clear,
    approvePending,
    rejectPending,
    undoAction,
  } = useConversation();
  const [draft, setDraft] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [conversation, pendingUser, streamingText, thinking, liveConfirmations]);

  async function handleSend() {
    const message = draft.trim();
    if (!message || isStreaming) return;
    setDraft("");
    await send(message);
  }

  const messages = conversation?.messages ?? [];
  const showEmptyState = !loading && messages.length === 0 && !pendingUser;

  return (
    <ViewActionsProvider value={{ approvePending, rejectPending, undoAction }}>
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
              actions={message.actions}
              onOpenView={selectView}
              onUndo={undoAction}
            />
          ))}

          {pendingUser && <MessageBubble role="user" content={pendingUser} />}

          {isStreaming && (
            <>
              <MessageBubble
                role="assistant"
                content={streamingText}
                thinking={thinking && streamingText.length === 0}
                viewReferences={liveConfirmations}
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
    </ViewActionsProvider>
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
  viewReferences,
  actions,
  onOpenView,
  onUndo,
}: {
  role: "user" | "assistant";
  content: string;
  thinking?: boolean;
  viewReferences?: ViewReference[];
  actions?: ConversationAction[];
  onOpenView?: (view: ViewReference) => void;
  onUndo?: (actionId: string) => Promise<void>;
}) {
  const isUser = role === "user";
  const views = viewReferences ?? [];
  const confirmations = views.filter(isConfirmation);
  const references = views.filter((view) => !isConfirmation(view));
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
      {confirmations.map((view, index) => (
        <div
          key={`${view.component_id}-${index}`}
          className="mt-2 w-full max-w-[80%]"
        >
          <ViewComponentHost
            componentId={view.component_id}
            payload={view.params}
          />
        </div>
      ))}
      {references.length > 0 && onOpenView && (
        <div className="mt-2 max-w-[80%]">
          <ViewReferenceList views={references} onOpenView={onOpenView} />
        </div>
      )}
      {actions && actions.length > 0 && onUndo && (
        <div className="max-w-[80%]">
          <ActionList actions={actions} onUndo={onUndo} />
        </div>
      )}
    </div>
  );
}
