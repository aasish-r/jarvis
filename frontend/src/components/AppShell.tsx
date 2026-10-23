import { useEffect, useRef, useState, type ReactNode } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { Button, Drawer } from "../ui";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { useBoardCoachChannel } from "./BoardCoachContext";
import { ConversationSpineProvider } from "./ConversationSpine";
import {
  HandoffLauncherProvider,
  HandoffSheet,
  type HandoffRequest,
} from "./HandoffSheet";
import { PanelSet } from "./PanelSet";
import { TopNav } from "./TopNav";
import { useConversationSpine } from "./useConversationSpine";

interface Props {
  userName: string;
  onLogout: () => void;
}

/** The `md` breakpoint the board switches from canvas to Today list at. */
const MOBILE_QUERY = "(max-width: 767px)";

function useIsMobileLayout(): boolean {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(MOBILE_QUERY).matches
      : false,
  );

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }
    const query = window.matchMedia(MOBILE_QUERY);
    const handleChange = () => setIsMobile(query.matches);
    handleChange();
    query.addEventListener?.("change", handleChange);
    return () => query.removeEventListener?.("change", handleChange);
  }, []);

  return isMobile;
}

export function AppShell({ userName, onLogout }: Props) {
  const location = useLocation();
  const navigate = useNavigate();
  const isHome = location.pathname === "/";
  // Below `md` the home is a single scroll region with a compact Conversation
  // bar (#218): the board list is the page and chat opens as an overlay. Other
  // routes keep their existing mobile behaviour.
  const isMobileLayout = useIsMobileLayout();
  const compactHome = isHome && isMobileLayout;
  const [mobileConversationOpen, setMobileConversationOpen] = useState(false);
  const [homeConversationCollapsed, setHomeConversationCollapsed] =
    useState(false);
  // Workspace expand/collapse is keyed by the history entry, so every newly
  // opened Workspace starts collapsed and Back/forward restore the zone the
  // entry was last in. The Conversation lives at `/` and is never its own entry.
  const [expandedWorkspaceKeys, setExpandedWorkspaceKeys] = useState<
    ReadonlySet<string>
  >(() => new Set());
  const [handoff, setHandoff] = useState<HandoffRequest | null>(null);
  // Canvas focus is the existing home collapse state plus the state to restore
  // when the handoff sheet closes; no global store and no new preference.
  const focusBeforeHandoff = useRef<boolean | null>(null);

  const isWorkspace = !isHome;
  const conversationCollapsed = isWorkspace
    ? !expandedWorkspaceKeys.has(location.key)
    : homeConversationCollapsed;

  function toggleConversation() {
    if (compactHome) {
      setMobileConversationOpen((open) => !open);
    } else if (isWorkspace) {
      setExpandedWorkspaceKeys((keys) => {
        const next = new Set(keys);
        if (next.has(location.key)) {
          next.delete(location.key);
        } else {
          next.add(location.key);
        }
        return next;
      });
    } else {
      setHomeConversationCollapsed((collapsed) => !collapsed);
    }
  }

  function openHandoff(request: HandoffRequest) {
    if (!isHome) return;
    focusBeforeHandoff.current = homeConversationCollapsed;
    setHomeConversationCollapsed(true);
    setMobileConversationOpen(false);
    setHandoff(request);
  }

  function cancelHandoff() {
    setHandoff(null);
    if (focusBeforeHandoff.current !== null) {
      setHomeConversationCollapsed(focusBeforeHandoff.current);
      focusBeforeHandoff.current = null;
    }
  }

  function confirmHandoff() {
    cancelHandoff();
    navigate("/planner");
  }

  if (compactHome) {
    return (
      <div className="flex h-screen flex-col bg-bg-page">
        <TopNav
          userName={userName}
          onLogout={onLogout}
          bellSlot={<BellDropdown />}
          railCollapsed={!mobileConversationOpen}
          onToggleRail={toggleConversation}
        />
        <ConversationSpineProvider>
          <HandoffLauncherProvider onOpen={openHandoff}>
            <div className="flex min-h-0 flex-1 flex-col">
              <main
                className="flex min-h-0 flex-1 flex-col"
                data-conversation={
                  mobileConversationOpen ? "open" : "collapsed"
                }
              >
                <div className="min-h-0 flex-1 overflow-y-auto">
                  <SidePanel workspace={null} />
                </div>
                <div className="shrink-0 border-t border-border-subtle bg-bg-card px-4 py-3">
                  <ConversationBar
                    open={mobileConversationOpen}
                    onToggle={toggleConversation}
                  />
                </div>
              </main>
              <Drawer
                open={mobileConversationOpen}
                onClose={() => setMobileConversationOpen(false)}
                title="Jarvis"
                testId="mobile-conversation-drawer"
              >
                <AssistantConversation />
              </Drawer>
              <HandoffSheet
                request={handoff}
                onCancel={cancelHandoff}
                onConfirm={confirmHandoff}
              />
            </div>
          </HandoffLauncherProvider>
        </ConversationSpineProvider>
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col bg-bg-page">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
        railCollapsed={conversationCollapsed}
        onToggleRail={toggleConversation}
      />
      <ConversationSpineProvider>
        <HandoffLauncherProvider onOpen={openHandoff}>
          <DesktopShell
            workspace={isWorkspace ? <Outlet /> : null}
            isWorkspace={isWorkspace}
            conversationCollapsed={conversationCollapsed}
            onToggleConversation={toggleConversation}
            handoff={handoff}
            onCancelHandoff={cancelHandoff}
            onConfirmHandoff={confirmHandoff}
          />
        </HandoffLauncherProvider>
      </ConversationSpineProvider>
    </div>
  );
}

/**
 * Desktop shell: the shell keeps the two panes side by side. On the board
 * the Conversation narrows and can collapse to the slim rail ("Expand board" /
 * "Show chat"); the rail carries a client-only unread dot for a new assistant
 * message (including the ephemeral coach line), cleared on expand.
 */
function DesktopShell({
  workspace,
  isWorkspace,
  conversationCollapsed,
  onToggleConversation,
  handoff,
  onCancelHandoff,
  onConfirmHandoff,
}: {
  workspace: ReactNode;
  isWorkspace: boolean;
  conversationCollapsed: boolean;
  onToggleConversation(): void;
  handoff: HandoffRequest | null;
  onCancelHandoff(): void;
  onConfirmHandoff(): void;
}) {
  const { conversation, panelSet } = useConversationSpine();
  const coachChannel = useBoardCoachChannel();
  const [unread, setUnread] = useState(false);
  const lastMessageCount = useRef(conversation?.messages.length ?? 0);
  // The board is the active view when the Panel Set is empty (the idle board)
  // or explicitly shows it; only then does the Conversation narrow.
  const boardVisible =
    !isWorkspace &&
    (panelSet.length === 0 ||
      panelSet.some((view) => view.component_id === "tasks.whiteboard"));

  useEffect(() => {
    const messages = conversation?.messages ?? [];
    const count = messages.length;
    if (count > lastMessageCount.current && conversationCollapsed) {
      const latest = messages[count - 1];
      if (latest?.role === "assistant") {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- unread tracks an external Conversation update
        setUnread(true);
      }
    }
    lastMessageCount.current = count;
  }, [conversation, conversationCollapsed]);

  useEffect(() => {
    if (!conversationCollapsed) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- expanding clears the dot
      setUnread(false);
    }
  }, [conversationCollapsed]);

  useEffect(() => {
    if (conversationCollapsed && coachChannel.ambientLine) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- the coach line is an external channel update
      setUnread(true);
    }
  }, [conversationCollapsed, coachChannel.ambientLine]);

  const widthClass = boardVisible
    ? "md:w-[min(36%,380px)]"
    : "md:w-[min(42%,440px)]";

  return (
    <>
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <aside
          data-testid="conversation-column"
          className={`${conversationCollapsed ? "hidden md:flex md:w-14" : `flex ${widthClass}`} min-h-0 shrink-0 border-b border-border-subtle bg-bg-card transition-[width] md:border-b-0 md:border-r`}
        >
          {conversationCollapsed ? (
            <button
              type="button"
              onClick={onToggleConversation}
              className="relative hidden w-14 items-start justify-center pt-5 text-sm text-text-muted hover:text-text-primary md:flex"
              aria-label="Expand Jarvis conversation"
              title={boardVisible ? "Show chat" : "Expand Jarvis conversation"}
            >
              J
              {unread ? (
                <span
                  data-testid="rail-unread-dot"
                  aria-label="New message"
                  className="absolute right-2.5 top-6 h-2 w-2 rounded-pill bg-accent-gold"
                />
              ) : null}
            </button>
          ) : (
            <div className="flex min-h-0 flex-1 flex-col">
              {boardVisible ? (
                <div className="flex justify-end px-6 pt-4 md:px-8">
                  <Button
                    variant="text"
                    size="sm"
                    onClick={onToggleConversation}
                  >
                    Expand board
                  </Button>
                </div>
              ) : null}
              <div className="flex min-h-0 flex-1 px-6 py-8 md:px-8 md:py-10">
                <AssistantConversation />
              </div>
            </div>
          )}
        </aside>
        <main
          data-testid="main-panel"
          className={`${conversationCollapsed ? "flex" : "hidden md:flex"} group min-h-0 min-w-0 flex-1`}
          data-conversation={conversationCollapsed ? "collapsed" : "open"}
        >
          <SidePanel workspace={workspace} />
        </main>
      </div>
      <HandoffSheet
        request={handoff}
        onCancel={onCancelHandoff}
        onConfirm={onConfirmHandoff}
      />
    </>
  );
}

/**
 * The compact Conversation bar on the mobile home: one tap expands the
 * existing AssistantConversation over the board without unmounting it.
 */
function ConversationBar({
  open,
  onToggle,
}: {
  open: boolean;
  onToggle: () => void;
}) {
  const { conversation } = useConversationSpine();
  const count = conversation?.messages.length ?? 0;
  const label =
    count === 0
      ? "Jarvis · no messages yet"
      : count === 1
        ? "Jarvis · 1 message"
        : `Jarvis · ${count} messages`;
  return (
    <Button
      variant="ghost"
      size="sm"
      fullWidth
      aria-expanded={open}
      onClick={onToggle}
      data-testid="mobile-conversation-bar"
    >
      {label}
    </Button>
  );
}

function SidePanel({ workspace }: { workspace: ReactNode }) {
  const { panelSet, idleViews } = useConversationSpine();
  const views = panelSet.length > 0 ? panelSet : idleViews;

  // The URL owns the right zone: a module route is a Workspace deep-link and
  // keeps the zone until you navigate away; `/` shows the Panel Set (or idle).
  // The Panel Set is ephemeral and never overrides an active Workspace.
  if (workspace) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">
        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">
          {workspace}
        </div>
      </aside>
    );
  }

  if (views.length === 0) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">
        <div className="m-auto flex flex-col items-center gap-3 px-6 py-8">
          <p className="text-sm text-text-dim">
            Ask Jarvis to bring something into view.
          </p>
        </div>
      </aside>
    );
  }

  return (
    <aside className="flex min-w-0 flex-1 bg-bg-rail">
      <PanelSet views={views} />
    </aside>
  );
}
