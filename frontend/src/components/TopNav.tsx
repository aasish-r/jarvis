import { useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { MenuItem, Popover } from "../ui";
import { VerbDropdown } from "./VerbDropdown";

interface Props {
  userName: string;
  onLogout: () => void;
  bellSlot: React.ReactNode;
  railCollapsed?: boolean;
  onToggleRail?: () => void;
}

const VERBS = [
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Learnings", path: "/learnings" },
    ],
    matchPaths: ["/journal", "/learnings"],
  },
  {
    label: "Health",
    defaultPath: "/fitness",
    items: [
      { label: "Physical", path: "/fitness" },
      { label: "Mental", path: "/mental-health" },
      { label: "Wholistic Health View", path: "/health" },
    ],
    matchPaths: ["/fitness", "/mental-health", "/health"],
  },
  {
    label: "Planner",
    defaultPath: "/tasks",
    items: [
      { label: "Tasks", path: "/tasks" },
      { label: "Calendar", path: "/planner" },
      { label: "Goals", path: "/goals" },
      { label: "Notes", path: "/notes" },
      { label: "Progress", path: "/progress" },
    ],
    matchPaths: ["/tasks", "/planner", "/goals", "/notes", "/progress"],
  },
  {
    label: "Money",
    defaultPath: "/money",
    items: [{ label: "Money", path: "/money" }],
    matchPaths: ["/money"],
  },
];

export function TopNav({
  userName,
  onLogout,
  bellSlot,
  railCollapsed,
  onToggleRail,
}: Props) {
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef<HTMLButtonElement>(null);

  return (
    <header className="h-14 bg-bg-card border-b border-border-subtle px-4 md:px-8 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-6">
        <Link
          to="/"
          className="font-serif text-sm font-medium tracking-tight text-text-primary hover:text-accent-gold"
        >
          Today
        </Link>

        {/* Desktop nav */}
        <nav className="hidden md:flex items-center gap-4">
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
        <button
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          className="md:hidden text-text-muted"
          aria-label="Menu"
        >
          <svg
            className="w-5 h-5"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={1.5}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5"
            />
          </svg>
        </button>
      </div>

      <div className="flex items-center gap-3">
        {bellSlot}
        <Link
          to="/settings"
          className="hidden md:flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-label text-text-muted hover:text-text-primary hover:bg-bg-chip transition-colors"
          title="Settings"
        >
          <svg
            className="w-3.5 h-3.5"
            viewBox="0 0 16 16"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M6.5 1.5h3l.5 2 1.5.7 1.8-1 2.1 2.1-1 1.8.7 1.5 2 .5v3l-2 .5-0.7 1.5 1 1.8-2.1 2.1-1.8-1-1.5.7-.5 2h-3l-.5-2-1.5-.7-1.8 1-2.1-2.1 1-1.8-.7-1.5-2-.5v-3l2-.5.7-1.5-1-1.8 2.1-2.1 1.8 1 1.5-.7.5-2z" />
            <circle cx="8" cy="8" r="2.5" />
          </svg>
        </Link>
        {onToggleRail && (
          <button
            onClick={onToggleRail}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-label transition-colors ${
              railCollapsed
                ? "text-text-muted hover:text-accent-gold hover:bg-accent-gold-pale/40"
                : "text-accent-gold bg-accent-gold-pale/30 hover:bg-accent-gold-pale/50"
            }`}
            title={railCollapsed ? "Show Jarvis panel" : "Hide Jarvis panel"}
          >
            <svg
              className="w-3.5 h-3.5"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
            >
              <rect x="1" y="2" width="14" height="12" rx="2" />
              <line x1="10" y1="2" x2="10" y2="14" />
            </svg>
            Jarvis
          </button>
        )}
        <div className="hidden md:block">
          <button
            ref={userMenuRef}
            onClick={() => setUserMenuOpen((open) => !open)}
            className="text-label text-text-muted hover:text-text-primary"
            aria-haspopup="menu"
            aria-expanded={userMenuOpen}
          >
            {userName} ▾
          </button>
          <Popover
            open={userMenuOpen}
            onClose={() => setUserMenuOpen(false)}
            anchorRef={userMenuRef}
            align="end"
            width={140}
          >
            <MenuItem
              onClick={() => {
                setUserMenuOpen(false);
                navigate("/limitations");
              }}
            >
              Limitations
            </MenuItem>
            <MenuItem
              onClick={() => {
                setUserMenuOpen(false);
                onLogout();
              }}
            >
              Log out
            </MenuItem>
          </Popover>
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
            </div>
          ))}
          <Link
            to="/settings"
            onClick={() => setMobileMenuOpen(false)}
            className="block text-sm text-text-secondary py-1"
          >
            Settings
          </Link>
          <Link
            to="/limitations"
            onClick={() => setMobileMenuOpen(false)}
            className="block text-sm text-text-secondary py-1"
          >
            Limitations
          </Link>
          <button
            onClick={() => {
              onLogout();
              setMobileMenuOpen(false);
            }}
            className="block text-sm text-text-muted py-1"
          >
            Log out
          </button>
        </div>
      )}
    </header>
  );
}
