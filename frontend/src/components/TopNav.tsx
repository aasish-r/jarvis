import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  HomeIcon,
  MenuIcon,
  MenuItem,
  MenuSeparator,
  SHELL_ICON_CLASS,
  ShellIconButton,
} from "../ui";
import { AccountMenu, AccountMenuItems } from "./AccountMenu";
import { RunningFocusChip } from "./RunningFocusChip";
import { VerbDropdown } from "./VerbDropdown";

interface Props {
  userName: string;
  onLogout: () => void;
  bellSlot: React.ReactNode;
  /** Below `md` only: opens the Conversation Drawer from the hamburger menu. */
  onOpenConversation?: () => void;
  /** Pressing Home: Home always lands on screen 1, leaving any Pane behind a chip. */
  onHome?: () => void;
}

const VERBS = [
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Focus", path: "/focus" },
    ],
    matchPaths: ["/journal", "/focus"],
  },
  {
    label: "Health",
    defaultPath: "/health",
    items: [],
    matchPaths: ["/health"],
  },
  {
    label: "Planner",
    defaultPath: "/tasks",
    items: [
      { label: "Tasks", path: "/tasks" },
      { label: "Calendar", path: "/planner" },
      { label: "Goals", path: "/goals" },
      { label: "Notes", path: "/notes" },
    ],
    matchPaths: ["/tasks", "/planner", "/goals", "/notes"],
  },
  {
    label: "Money",
    defaultPath: "/money",
    items: [],
    matchPaths: ["/money"],
  },
];

export function TopNav({
  userName,
  onLogout,
  bellSlot,
  onOpenConversation,
  onHome,
}: Props) {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <header className="relative flex h-14 shrink-0 items-center justify-between border-b border-border-subtle bg-bg-card px-4 md:px-8">
      <div className="flex items-center gap-4">
        <Link
          to="/"
          aria-label="Home"
          title="Home"
          onClick={onHome}
          aria-current={location.pathname === "/" ? "page" : undefined}
          className={SHELL_ICON_CLASS}
        >
          <HomeIcon />
        </Link>

        {/* Desktop nav */}
        <nav className="hidden md:flex items-center gap-4" aria-label="Main">
          {VERBS.map((verb) => (
            <VerbDropdown
              key={verb.label}
              label={verb.label}
              defaultPath={verb.defaultPath}
              items={verb.items}
              isActive={verb.matchPaths.some((p) =>
                location.pathname.startsWith(p),
              )}
            />
          ))}
        </nav>

        {/* Mobile hamburger */}
        <ShellIconButton
          label="Menu"
          aria-expanded={mobileMenuOpen}
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          className="md:hidden"
        >
          <MenuIcon />
        </ShellIconButton>
      </div>

      <div className="flex items-center gap-2">
        <RunningFocusChip />
        {bellSlot}
        <div className="hidden md:block">
          <AccountMenu userName={userName} onLogout={onLogout} />
        </div>
      </div>

      {/* Mobile menu dropdown */}
      {mobileMenuOpen && (
        <div className="md:hidden absolute top-14 left-0 right-0 bg-bg-card border-b border-border-default z-50 px-4 py-3 space-y-2">
          {VERBS.map((verb) => (
            <div key={verb.label} className="space-y-1">
              <Link
                to={verb.defaultPath}
                onClick={() => setMobileMenuOpen(false)}
                className="block text-sm text-text-primary py-1"
              >
                {verb.label}
              </Link>
              {verb.items.length > 0 && (
                <div className="pl-3 space-y-1 border-l border-border-subtle">
                  {verb.items.map((item) => (
                    <Link
                      key={item.path}
                      to={item.path}
                      onClick={() => setMobileMenuOpen(false)}
                      className="block text-xs text-text-secondary py-1"
                    >
                      {item.label}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ))}
          {onOpenConversation && (
            <MenuItem
              onClick={() => {
                setMobileMenuOpen(false);
                onOpenConversation();
              }}
            >
              Jarvis
            </MenuItem>
          )}
          <MenuSeparator />
          <AccountMenuItems
            onLogout={onLogout}
            onDone={() => setMobileMenuOpen(false)}
          />
        </div>
      )}
    </header>
  );
}
