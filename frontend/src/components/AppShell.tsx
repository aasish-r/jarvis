import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Outlet, useLocation } from "react-router-dom";
import {
  Button,
  ChevronRightIcon,
  Drawer,
  ShellIconButton,
  Text,
  useIsMobileLayout,
} from "../ui";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { ConversationSpineProvider } from "./ConversationSpine";
import {
  ConversationRevealContext,
  PaneRevealContext,
} from "./conversationReveal";
import { PanelSet } from "./PanelSet";
import { Home } from "../pages/Home";
import { PlannerHandoffProvider } from "./PlannerHandoff";
import { TopNav } from "./TopNav";
import {
  SlotFollowUpContext,
  useSlotFollowUpState,
} from "../hooks/useSlotFollowUp";
import { useRail, useRailShortcut } from "../hooks/useRail";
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
  // What follows a finished focus session (editor, check-in), shared so the
  // top bar's chip can hand it to the Planner from any route.
  const followUp = useSlotFollowUpState();
  return (
    <ConversationSpineProvider>
      <SlotFollowUpContext.Provider value={followUp}>
        <AppShellBody userName={userName} onLogout={onLogout} />
      </SlotFollowUpContext.Provider>
    </ConversationSpineProvider>
  );
}

function AppShellBody({ userName, onLogout }: Props) {
  const location = useLocation();
  const isHome = location.pathname === "/";
  // Below `md` the home is a single scroll region with a compact Conversation
  // bar (#218): the board list is the page and chat opens as a Drawer. Every
  // other route keeps its page and reaches the Conversation from the top bar's
  // menu.
  const isMobileLayout = useIsMobileLayout();
  const compactHome = isHome && isMobileLayout;
  // One owner of "is the Conversation open": the desktop rail or, below `md`,
  // its Drawer. Desktop remembers the choice; Ctrl+. flips it anywhere.
  const { railOpen, setRailOpen, toggleRail } = useRail(isMobileLayout);
  useRailShortcut(toggleRail);

  // The Pane covers Home's screens until Home is pressed. Pressing Home parks
  // the Pane behind a chip (it stays reachable); any new Pane covers Home again.
  // `paneSeq` counts Panes Jarvis opened, so "parked" means "the one at parkedSeq".
  const {
    paneSeq = 0,
    awaitingApproval = 0,
    loading = false,
  } = useConversationSpine();
  const [parkedSeq, setParkedSeq] = useState<number | null>(0);
  const paneParked = parkedSeq === paneSeq;
  const parkPane = useCallback(() => setParkedSeq(paneSeq), [paneSeq]);
  const showPane = useCallback(() => setParkedSeq(null), []);

  /**
   * A bell suggestion opens as a review in the Conversation: the seed lands the
   * review Pane in the Panel Set, and this makes sure the Conversation itself is
   * visible to talk to.
   */
  const openConversationForReview = useCallback(
    () => setRailOpen(true),
    [setRailOpen],
  );
  // Showing a Pane gets the Conversation out of the way where it covers it.
  const revealPane = useCallback(() => {
    if (isMobileLayout) setRailOpen(false);
  }, [isMobileLayout, setRailOpen]);

  useSuggestionDeepLink(openConversationForReview);

  // A confirmation is the Assistant asking a question, on any route: when a new
  // one arrives, open the Conversation so it is seen. A thread that loads with
  // one already waiting is the baseline, not news.
  const seenAwaiting = useRef<number | null>(null);
  useEffect(() => {
    if (loading) return;
    if (
      seenAwaiting.current !== null &&
      awaitingApproval > seenAwaiting.current
    ) {
      setRailOpen(true);
    }
    seenAwaiting.current = awaitingApproval;
  }, [awaitingApproval, loading, setRailOpen]);

  const bellSlot = (
    <BellDropdown onOpenConversation={openConversationForReview} />
  );

  return (
    <div className="flex h-screen flex-col bg-bg-page">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={bellSlot}
        onOpenConversation={
          isMobileLayout ? openConversationForReview : undefined
        }
        onHome={parkPane}
      />
      <PlannerHandoffProvider>
        <ConversationRevealContext.Provider value={openConversationForReview}>
          <PaneRevealContext.Provider value={revealPane}>
            {isMobileLayout ? (
              <MobileShell
                compactHome={compactHome}
                workspace={isHome ? null : <Outlet />}
                paneParked={paneParked}
                onShowPane={showPane}
                railOpen={railOpen}
                onSetRailOpen={setRailOpen}
              />
            ) : (
              <DesktopShell
                workspace={isHome ? null : <Outlet />}
                paneParked={paneParked}
                onShowPane={showPane}
                railOpen={railOpen}
                onToggleRail={toggleRail}
              />
            )}
          </PaneRevealContext.Provider>
        </ConversationRevealContext.Provider>
      </PlannerHandoffProvider>
    </div>
  );
}

/**
 * Below `md`: the page fills the screen and the Conversation is a Drawer,
 * opened from the compact bar on Home or the top bar's menu anywhere else.
 */
function MobileShell({
  compactHome,
  workspace,
  paneParked,
  onShowPane,
  railOpen,
  onSetRailOpen,
}: {
  compactHome: boolean;
  workspace: ReactNode;
  paneParked: boolean;
  onShowPane(): void;
  railOpen: boolean;
  onSetRailOpen(open: boolean): void;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <main
        className="flex min-h-0 flex-1 flex-col"
        data-conversation={railOpen ? "open" : "collapsed"}
      >
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <SidePanel
            workspace={workspace}
            paneParked={paneParked}
            onShowPane={onShowPane}
          />
        </div>
        {compactHome && (
          <div className="shrink-0 border-t border-border-subtle bg-bg-card px-4 py-3">
            <ConversationBar
              open={railOpen}
              onToggle={() => onSetRailOpen(!railOpen)}
            />
          </div>
        )}
      </main>
      <Drawer
        open={railOpen}
        onClose={() => onSetRailOpen(false)}
        title="Jarvis"
        testId="mobile-conversation-drawer"
      >
        <AssistantConversation />
      </Drawer>
    </div>
  );
}

/**
 * Desktop shell: the Conversation rail and the page side by side. Collapsed,
 * the rail is a 56px strip with a "J", the expand chevron and, when a reply
 * arrived while collapsed, a client-only unread dot (cleared on expand). The
 * Conversation stays mounted while collapsed so the draft survives.
 */
function DesktopShell({
  workspace,
  paneParked,
  onShowPane,
  railOpen,
  onToggleRail,
}: {
  workspace: ReactNode;
  paneParked: boolean;
  onShowPane(): void;
  railOpen: boolean;
  onToggleRail(): void;
}) {
  const { conversation, awaitingApproval = 0 } = useConversationSpine();
  const [unread, setUnread] = useState(false);
  const lastMessageCount = useRef(conversation?.messages.length ?? 0);

  useEffect(() => {
    const messages = conversation?.messages ?? [];
    const count = messages.length;
    if (count > lastMessageCount.current && !railOpen) {
      const latest = messages[count - 1];
      if (latest?.role === "assistant") {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- unread tracks an external Conversation update
        setUnread(true);
      }
    }
    lastMessageCount.current = count;
  }, [conversation, railOpen]);

  useEffect(() => {
    if (railOpen) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- expanding clears the dot
      setUnread(false);
    }
  }, [railOpen]);

  return (
    <div className="flex min-h-0 flex-1 flex-row">
      <aside
        data-testid="conversation-column"
        className={`${railOpen ? "w-[min(36%,380px)]" : "w-14"} flex min-h-0 shrink-0 border-r border-border-subtle bg-bg-card transition-[width]`}
      >
        {!railOpen && (
          <div
            data-testid="conversation-strip"
            className="relative flex w-14 flex-col items-center gap-2 pt-2"
          >
            <ShellIconButton
              label="Expand conversation"
              title="Expand conversation (Ctrl+.)"
              onClick={onToggleRail}
            >
              <ChevronRightIcon />
            </ShellIconButton>
            <Text variant="body" aria-hidden="true">
              J
            </Text>
            {awaitingApproval > 0 ? (
              <span
                data-testid="rail-attention-dot"
                role="img"
                aria-label="Waiting for your approval"
                className="h-2 w-2 rounded-pill bg-accent-umber"
              />
            ) : unread ? (
              <span
                data-testid="rail-unread-dot"
                role="img"
                aria-label="New message"
                className="h-2 w-2 rounded-pill bg-accent-gold"
              />
            ) : null}
          </div>
        )}
        <div
          hidden={!railOpen}
          className="flex min-h-0 min-w-0 flex-1 flex-col px-6 py-8 md:px-8 md:py-10"
        >
          <AssistantConversation onCollapse={onToggleRail} />
        </div>
      </aside>
      <main
        data-testid="main-panel"
        className="group flex min-h-0 min-w-0 flex-1"
        data-conversation={railOpen ? "open" : "collapsed"}
      >
        <SidePanel
          workspace={workspace}
          paneParked={paneParked}
          onShowPane={onShowPane}
        />
      </main>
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
  const { conversation, awaitingApproval = 0 } = useConversationSpine();
  const count = conversation?.messages.length ?? 0;
  const label =
    awaitingApproval > 0
      ? "Jarvis · waiting for your approval"
      : count === 0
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

function SidePanel({
  workspace,
  paneParked,
  onShowPane,
}: {
  workspace: ReactNode;
  paneParked: boolean;
  onShowPane(): void;
}) {
  const { panelSet } = useConversationSpine();

  // The URL owns the right zone: a module route is a Workspace deep-link and
  // keeps the zone until you navigate away. On `/` the Pane covers Home's
  // screens while it is fresh; Home pressed leaves it behind a chip.
  if (workspace) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">
        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">
          {workspace}
        </div>
      </aside>
    );
  }

  if (panelSet.length > 0 && !paneParked) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">
        <PanelSet views={panelSet} />
      </aside>
    );
  }

  return (
    <aside className="flex min-w-0 flex-1 flex-col bg-bg-rail">
      {panelSet.length > 0 ? (
        <div className="shrink-0 px-4 pt-3 md:px-8">
          <Button
            variant="ghost"
            size="sm"
            data-testid="pane-chip"
            onClick={onShowPane}
          >
            Jarvis is showing: {panelSet[0].title} ›
          </Button>
        </div>
      ) : null}
      <Home />
    </aside>
  );
}
