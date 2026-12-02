import { useEffect, useRef, useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Button, Drawer, useIsMobileLayout } from "../ui";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { ConversationSpineProvider } from "./ConversationSpine";
import {
  ConversationRevealContext,
  PaneRevealContext,
} from "./conversationReveal";
import { PanelSet } from "./PanelSet";
import { PlannerHandoffProvider } from "./PlannerHandoff";
import { TopNav } from "./TopNav";
import { useSuggestionDeepLink } from "../hooks/useSuggestionDeepLink";
import { useConversationSpine } from "./useConversationSpine";

interface Props {
  userName: string;
  onLogout: () => void;
}

/**
 * The shell composition root. The Conversation spine sits above the top bar so
 * a bell tap can seed a review into the Conversation's Panel Set (the bell is
 * rendered inside `TopNav`, which would otherwise be a sibling of the provider).
 */
export function AppShell({ userName, onLogout }: Props) {
  return (
    <ConversationSpineProvider>
      <AppShellBody userName={userName} onLogout={onLogout} />
    </ConversationSpineProvider>
  );
}

function AppShellBody({ userName, onLogout }: Props) {
  const location = useLocation();
  const isHome = location.pathname === "/";
  // Below `md` the home is a single scroll region with a compact Conversation
  // bar (#218): the board list is the page and chat opens as an overlay. Other
  // routes keep their existing mobile behaviour.
  const isMobileLayout = useIsMobileLayout();
  const compactHome = isHome && isMobileLayout;
  const [mobileConversationOpen, setMobileConversationOpen] = useState(false);
  const [homeConversationCollapsed, setHomeConversationCollapsed] =
    useState(false);
  // Workspace expand/collapse is keyed by the history entry, so Back/forward
  // restore the zone the entry was last in. On desktop every newly opened
  // Workspace starts with the Conversation open on the left; below `md` the
  // open Conversation would cover the Workspace, so it starts collapsed there.
  // The set holds the entries the user flipped away from that default. The
  // Conversation lives at `/` and is never its own entry.
  const [toggledWorkspaceKeys, setToggledWorkspaceKeys] = useState<
    ReadonlySet<string>
  >(() => new Set());

  const isWorkspace = !isHome;
  const workspaceStartsCollapsed = isMobileLayout;
  // Settings sections (#556) are history entries of one page: they share one
  // collapse state, so moving between sections keeps the Conversation where
  // the user left it while Back still walks the sections.
  const collapseKey = location.pathname.startsWith("/settings")
    ? "/settings"
    : location.key;
  const conversationCollapsed = isWorkspace
    ? toggledWorkspaceKeys.has(collapseKey) !== workspaceStartsCollapsed
    : homeConversationCollapsed;

  function toggleConversation() {
    if (compactHome) {
      setMobileConversationOpen((open) => !open);
    } else if (isWorkspace) {
      setToggledWorkspaceKeys((keys) => {
        const next = new Set(keys);
        if (next.has(collapseKey)) {
          next.delete(collapseKey);
        } else {
          next.add(collapseKey);
        }
        return next;
      });
    } else {
      setHomeConversationCollapsed((collapsed) => !collapsed);
    }
  }

  /**
   * A bell suggestion opens as a review in the Conversation: the seed lands the
   * review Pane in the Panel Set, and this makes sure the Conversation itself is
   * visible to talk to. A bell review navigates to `/`, so the home state
   * expands (the mobile Drawer is the home's collapsed Conversation). A reveal
   * from a Workspace (Discuss on a journal margin note) also expands the
   * current entry, since Workspace collapse is keyed by `location.key`.
   */
  function openConversationForReview() {
    setMobileConversationOpen(true);
    setHomeConversationCollapsed(false);
    if (isWorkspace) {
      // Open means "toggled" where the default is collapsed, and "not
      // toggled" where the default is open.
      setToggledWorkspaceKeys((keys) => {
        if (keys.has(collapseKey) === workspaceStartsCollapsed) return keys;
        const next = new Set(keys);
        if (workspaceStartsCollapsed) {
          next.add(collapseKey);
        } else {
          next.delete(collapseKey);
        }
        return next;
      });
    }
  }

  useSuggestionDeepLink(openConversationForReview);

  const bellSlot = (
    <BellDropdown onOpenConversation={openConversationForReview} />
  );

  if (compactHome) {
    return (
      <div className="flex h-screen flex-col bg-bg-page">
        <TopNav
          userName={userName}
          onLogout={onLogout}
          bellSlot={bellSlot}
          railCollapsed={!mobileConversationOpen}
          onToggleRail={toggleConversation}
        />
        <PlannerHandoffProvider>
          <div className="flex min-h-0 flex-1 flex-col">
            <main
              className="flex min-h-0 flex-1 flex-col"
              data-conversation={mobileConversationOpen ? "open" : "collapsed"}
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
              <PaneRevealContext.Provider
                value={() => setMobileConversationOpen(false)}
              >
                <AssistantConversation />
              </PaneRevealContext.Provider>
            </Drawer>
          </div>
        </PlannerHandoffProvider>
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col bg-bg-page">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={bellSlot}
        railCollapsed={conversationCollapsed}
        onToggleRail={toggleConversation}
      />
      <PlannerHandoffProvider>
        <ConversationRevealContext.Provider value={openConversationForReview}>
          <PaneRevealContext.Provider
            value={() => setMobileConversationOpen(false)}
          >
            <DesktopShell
              workspace={isWorkspace ? <Outlet /> : null}
              isWorkspace={isWorkspace}
              conversationCollapsed={conversationCollapsed}
              onToggleConversation={toggleConversation}
            />
          </PaneRevealContext.Provider>
        </ConversationRevealContext.Provider>
      </PlannerHandoffProvider>
    </div>
  );
}

/**
 * Desktop shell: the shell keeps the two panes side by side. On the board
 * the Conversation narrows and can collapse to the slim rail (the top bar's
 * Jarvis toggle, reversed by "Show chat"); the rail carries a client-only
 * unread dot for a new assistant message, cleared on expand.
 */
function DesktopShell({
  workspace,
  isWorkspace,
  conversationCollapsed,
  onToggleConversation,
}: {
  workspace: ReactNode;
  isWorkspace: boolean;
  conversationCollapsed: boolean;
  onToggleConversation(): void;
}) {
  const { conversation, panelSet } = useConversationSpine();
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

  return (
    <>
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <aside
          data-testid="conversation-column"
          className={`${conversationCollapsed ? "hidden md:flex md:w-14" : `flex md:w-[min(36%,380px)]`} min-h-0 shrink-0 border-b border-border-subtle bg-bg-card transition-[width] md:border-b-0 md:border-r`}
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
            <div className="flex min-h-0 min-w-0 flex-1 flex-col px-6 py-8 md:px-8 md:py-10">
              <AssistantConversation />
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
