import { useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { ConversationSpineProvider } from "./ConversationSpine";
import { DayLine } from "./DayLine";
import { PanelSet } from "./PanelSet";
import { SessionResolutionStarter } from "./SessionResolutionStarter";
import { TopNav } from "./TopNav";
import { useConversationSpine } from "./useConversationSpine";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  const location = useLocation();
  const [homeConversationCollapsed, setHomeConversationCollapsed] =
    useState(false);
  // Workspace expand/collapse is keyed by the history entry, so every newly
  // opened Workspace starts collapsed and Back/forward restore the zone the
  // entry was last in. The Conversation lives at `/` and is never its own entry.
  const [expandedWorkspaceKeys, setExpandedWorkspaceKeys] = useState<
    ReadonlySet<string>
  >(() => new Set());
  const isWorkspace = location.pathname !== "/";
  const conversationCollapsed = isWorkspace
    ? !expandedWorkspaceKeys.has(location.key)
    : homeConversationCollapsed;

  function toggleConversation() {
    if (isWorkspace) {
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
        <SessionResolutionStarter />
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
            <SidePanel
              workspace={location.pathname === "/" ? null : <Outlet />}
            />
          </main>
        </div>
      </ConversationSpineProvider>
    </div>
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
          <DayLine />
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
