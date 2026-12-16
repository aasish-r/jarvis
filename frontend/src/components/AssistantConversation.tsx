import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { listMemories } from "../api/memories";
import { onComposerSeed, takeComposerSeed } from "../lib/composerSeed";
import { buildMemoryGroups } from "../lib/memoryGroups";
import type { ConversationAction, ViewReference } from "../types/conversation";
import {
  Button,
  ChevronLeftIcon,
  EmptyState,
  Heading,
  LoadingText,
  Markdown,
  ShellIconButton,
  Text,
  Textarea,
  useToast,
} from "../ui";
import {
  ConfirmationCard,
  type ConfirmationPayload,
} from "../viewComponents/ConfirmationCard";
import { CONFIRMATION_COMPONENT_ID } from "../viewComponents";
import { useRevealPane } from "./conversationReveal";
import { HealthPrompts } from "./HealthPrompts";
import {
  useConversationSpine,
  useConversationStream,
} from "./useConversationSpine";

const HEALTH_PLACEHOLDER =
  "Tell Jarvis what you ate, how you slept, or drop in a report…";

interface Props {
  /** Collapses the rail; omitted where the Conversation is a Drawer. */
  onCollapse?: () => void;
}

/** Within this many pixels of the bottom counts as "reading the latest". */
const NEAR_BOTTOM_PX = 80;

export function AssistantConversation({ onCollapse }: Props) {
  const {
    conversation,
    loading,
    send,
    clear,
    undoAction,
    openInPane,
    unsavedConfirmations = [],
  } = useConversationSpine();
  const { pendingUser, streamingText, thinking, error, isStreaming } =
    useConversationStream();
  const [draft, setDraft] = useState("");
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const nearBottomRef = useRef(true);
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const revealPane = useRevealPane();

  // A page can put text in the composer (the Journal's Discuss, Money's
  // "Name it"). Nothing is
  // sent: the owner reads it, adds what to do, and sends.
  useEffect(() => {
    const apply = () => {
      const seed = takeComposerSeed();
      if (seed === null) return;
      setDraft(seed);
      composerRef.current?.focus();
    };
    apply();
    return onComposerSeed(apply);
  }, []);

  // Follow the reply only while the reader is near the bottom, and without
  // smooth animation per token (each token would restart the animation).
  useEffect(() => {
    if (!nearBottomRef.current) return;
    bottomRef.current?.scrollIntoView({
      behavior: isStreaming ? "auto" : "smooth",
    });
  }, [conversation, pendingUser, streamingText, thinking, isStreaming]);

  function trackScroll() {
    const el = transcriptRef.current;
    if (!el) return;
    nearBottomRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight <= NEAR_BOTTOM_PX;
  }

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

  /**
   * "Saved under Planning" is a door: read memories the way Settings does and
   * open What Jarvis knows in the Pane at that memory. The Pane lives at `/`,
   * so a Workspace route goes home to show it; the Conversation stays in view.
   */
  async function openMemory(memoryId: string) {
    let read: Awaited<ReturnType<typeof listMemories>>;
    try {
      read = await listMemories();
    } catch {
      toast({
        message: "Couldn't open what Jarvis knows. Please try again.",
        tone: "danger",
      });
      return;
    }
    const { memories, total, enabled } = read;
    openInPane([
      {
        component_id: "memory.list",
        title: "What Jarvis knows",
        params: {
          groups: buildMemoryGroups(memories),
          total,
          enabled,
          focus_memory_id: memoryId,
          // A fresh value per tap, so a second tap scrolls back to the row.
          opened_at: Date.now(),
        },
      },
    ]);
    revealPane();
    if (location.pathname !== "/") navigate("/");
  }

  /**
   * A reply that came with a view carries a small reference chip. The view
   * itself never renders in the rail: tapping the chip reopens it as the Pane,
   * which covers Home (G4).
   */
  function openViews(views: ViewReference[]) {
    openInPane(views);
    revealPane();
    // The Pane's Add button adds to the page the owner came from (Health).
    if (location.pathname !== "/")
      navigate("/", { state: { paneFrom: location.pathname } });
  }

  async function handleSend() {
    const message = draft.trim();
    if (!message || isStreaming) return;
    setDraft("");
    nearBottomRef.current = true;
    let sent = false;
    try {
      sent = await send(message);
    } catch {
      toast({ message: "Couldn't send that. Try again.", tone: "danger" });
    }
    // A failed turn gives the message back, unless the owner already typed a
    // new one meanwhile.
    if (!sent) setDraft((current) => current || message);
  }

  /** "Not these": put the batch back, then ask Jarvis to find out which rows were meant. */
  async function notThese(actionId: string) {
    await undoAction(actionId);
    try {
      await send("Not these. Ask me which payments I meant.");
    } catch {
      toast({ message: "Couldn't send that. Try again.", tone: "danger" });
    }
  }

  const messages = conversation?.messages ?? [];
  const onHealth = location.pathname === "/health";
  const showEmptyState = !loading && messages.length === 0 && !pendingUser;

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="mb-4 flex items-center justify-between">
        <Heading variant="hero">Jarvis</Heading>
        <div className="flex items-center gap-2">
          <Button
            variant="text"
            size="sm"
            onClick={() => void handleClear()}
            disabled={isStreaming}
          >
            Clear
          </Button>
          {onCollapse && (
            <ShellIconButton
              label="Collapse conversation"
              title="Collapse conversation (Ctrl+.)"
              onClick={onCollapse}
            >
              <ChevronLeftIcon />
            </ShellIconButton>
          )}
        </div>
      </div>

      <div
        ref={transcriptRef}
        onScroll={trackScroll}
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
            views={message.view_references}
            onOpenViews={openViews}
            onUndo={undoAction}
            onNotThese={notThese}
            onOpenMemory={openMemory}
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

        {unsavedConfirmations.map((view) => (
          <div
            key={String(view.params.pending_action_id)}
            className="max-w-[80%]"
          >
            <ConfirmationCard payload={confirmationPayload(view)} />
          </div>
        ))}

        {error && (
          <Text as="p" variant="body" className="text-accent-red">
            {error}
          </Text>
        )}

        <div ref={bottomRef} />
      </div>

      {onHealth && (
        <div className="mt-6">
          <HealthPrompts onPick={setDraft} />
        </div>
      )}

      <div className={`${onHealth ? "mt-2" : "mt-6"} flex items-end gap-2`}>
        <Textarea
          ref={composerRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            // Enter that confirms an IME candidate is not a send.
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing &&
              e.keyCode !== 229
            ) {
              e.preventDefault();
              void handleSend();
            }
          }}
          rows={1}
          grow
          placeholder={onHealth ? HEALTH_PLACEHOLDER : "Message Jarvis…"}
          aria-label="Message Jarvis"
          id="jarvis-box"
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
  onNotThese,
  onOpenMemory,
}: {
  actions: ConversationAction[];
  onUndo: (actionId: string) => Promise<void>;
  onNotThese?: (actionId: string) => Promise<void>;
  onOpenMemory?: (memoryId: string) => Promise<void>;
}) {
  const [pendingId, setPendingId] = useState<string | null>(null);
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {actions.map((action) => {
        const memory = action.memory;
        const openable =
          Boolean(onOpenMemory) &&
          memory != null &&
          !memory.private &&
          memory.active &&
          memory.memory_id != null;
        if (memory && action.undoable) {
          return (
            <span key={action.id} className="flex items-center gap-1">
              {openable ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    void onOpenMemory?.(memory.memory_id as string)
                  }
                >
                  {action.label}
                </Button>
              ) : (
                <Text variant="label">{action.label}</Text>
              )}
              <Button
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
                Undo
              </Button>
            </span>
          );
        }
        return action.undoable ? (
          <span key={action.id} className="flex flex-wrap items-center gap-1">
            <Button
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
            {action.capability_name === "finance.annotate_transactions" &&
            onNotThese ? (
              <Button
                type="button"
                variant="quiet"
                size="sm"
                disabled={pendingId !== null}
                onClick={() => {
                  setPendingId(action.id);
                  void onNotThese(action.id).finally(() => setPendingId(null));
                }}
              >
                Not these
              </Button>
            ) : null}
          </span>
        ) : (
          <Text key={action.id} variant="label">
            {action.status === "undone"
              ? `${action.label} undone`
              : `${action.label} applied`}
          </Text>
        );
      })}
    </div>
  );
}

function confirmationPayload(view: ViewReference): ConfirmationPayload {
  return view.params as ConfirmationPayload;
}

function MessageBubble({
  role,
  content,
  thinking,
  actions,
  views,
  onOpenViews,
  onUndo,
  onNotThese,
  onOpenMemory,
}: {
  role: "user" | "assistant";
  content: string;
  thinking?: boolean;
  actions?: ConversationAction[];
  views?: ViewReference[];
  onOpenViews?: (views: ViewReference[]) => void;
  onUndo?: (actionId: string) => Promise<void>;
  onNotThese?: (actionId: string) => Promise<void>;
  onOpenMemory?: (memoryId: string) => Promise<void>;
}) {
  const isUser = role === "user";
  // A confirmation is the Assistant's question: it renders right here with its
  // own Approve and Reject, so it carries no reference chip.
  const chipViews = views?.filter(
    (view) => view.component_id !== CONFIRMATION_COMPONENT_ID,
  );
  const confirmations =
    views?.filter((view) => view.component_id === CONFIRMATION_COMPONENT_ID) ??
    [];
  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      <div
        className={`max-w-[80%] wrap-anywhere ${isUser ? "whitespace-pre-wrap" : ""} rounded-lg px-4 py-2 text-sm ${
          isUser
            ? "bg-bg-button-primary text-text-oncard-dark"
            : "border border-border-subtle bg-bg-card text-text-primary"
        }`}
      >
        {thinking ? (
          <Text variant="dim">Thinking…</Text>
        ) : isUser ? (
          content
        ) : (
          <Markdown>{content}</Markdown>
        )}
      </div>
      {confirmations.map((view) => (
        <div
          key={String(view.params.pending_action_id)}
          className="mt-2 w-full max-w-[80%]"
        >
          <ConfirmationCard payload={confirmationPayload(view)} />
        </div>
      ))}
      {chipViews && chipViews.length > 0 && onOpenViews && (
        <div className="mt-1 flex max-w-[80%] flex-wrap gap-1">
          {chipViews.map((view) => (
            <Button
              key={view.component_id}
              type="button"
              variant="ghost"
              size="sm"
              data-testid="view-reference-chip"
              onClick={() =>
                onOpenViews([view, ...chipViews.filter((v) => v !== view)])
              }
            >
              {view.title} ›
            </Button>
          ))}
        </div>
      )}
      {actions && actions.length > 0 && onUndo && (
        <div className="max-w-[80%]">
          <ActionList
            actions={actions}
            onUndo={onUndo}
            onNotThese={onNotThese}
            onOpenMemory={onOpenMemory}
          />
        </div>
      )}
    </div>
  );
}
