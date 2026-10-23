import { useEffect, useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Button, Drawer } from "../ui";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { ConversationSpineProvider } from "./ConversationSpine";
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
              <AssistantConversation />
            </Drawer>
          </div>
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
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          <aside
            className={`${conversationCollapsed ? "hidden md:flex md:w-14" : "flex md:w-[min(42%,440px)]"} min-h-0 shrink-0 border-b border-border-subtle bg-bg-card transition-[width] md:border-b-0 md:border-r`}
          >
            {conversationCollapsed ? (
              <button
                type="button"
                onClick={toggleConversation}
                className="hidden w-14 items-start justify-center pt-5 text-sm text-text-muted hover:text-text-primary md:flex"
                aria-label="Expand Jarvis conversation"
                title="Expand Jarvis conversation"
              >
                J
              </button>
            ) : (
              <div className="flex min-h-0 flex-1 px-6 py-8 md:px-8 md:py-10">
                <AssistantConversation />
              </div>
            )}
          </aside>
          <main
            className={`${conversationCollapsed ? "flex" : "hidden md:flex"} group min-h-0 min-w-0 flex-1`}
            data-conversation={conversationCollapsed ? "collapsed" : "open"}
          >
            <SidePanel workspace={isWorkspace ? <Outlet /> : null} />
          </main>
        </div>
      </ConversationSpineProvider>
    </div>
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
