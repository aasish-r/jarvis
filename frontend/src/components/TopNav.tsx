import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { VerbDropdown } from "./VerbDropdown";

interface Props {
  userName: string;
  onLogout: () => void;
  bellSlot: React.ReactNode;
}

const VERBS = [
  {
    label: "Today",
    defaultPath: "/",
    items: [],
    matchPaths: ["/"],
  },
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Weekly summary", path: "/weekly-summary" },
    ],
    matchPaths: ["/journal", "/weekly-summary"],
  },
  {
    label: "Track",
    defaultPath: "/goals",
    items: [
      { label: "Goals", path: "/goals" },
      { label: "Progress", path: "/progress" },
    ],
    matchPaths: ["/goals", "/progress"],
  },
  {
    label: "Plan",
    defaultPath: "/tasks",
    items: [{ label: "Tasks", path: "/tasks" }],
    matchPaths: ["/tasks"],
  },
];

export function TopNav({ userName, onLogout, bellSlot }: Props) {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <header className="h-14 bg-bg-card border-b border-border-subtle px-4 md:px-8 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-6">
        <span className="font-serif text-sm font-medium tracking-tight text-text-primary">
          Jarvis
        </span>

        {/* Desktop nav */}
        <nav className="hidden md:flex items-center gap-4">
          {VERBS.map((verb) => (
            <VerbDropdown
              key={verb.label}
              label={verb.label}
              defaultPath={verb.defaultPath}
              items={verb.items}
              isActive={verb.matchPaths.some((p) =>
                p === "/"
                  ? location.pathname === "/"
                  : location.pathname.startsWith(p),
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

      <div className="flex items-center gap-4">
        {bellSlot}
        <div className="relative group hidden md:block">
          <button className="text-[11px] text-text-muted hover:text-text-primary">
            {userName} ▾
          </button>
          <div className="hidden group-hover:block absolute right-0 top-full mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[120px] z-50">
            <button
              onClick={onLogout}
              className="block w-full text-left px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              Log out
            </button>
          </div>
        </div>
      </div>

      {/* Mobile menu dropdown */}
      {mobileMenuOpen && (
        <div className="md:hidden absolute top-14 left-0 right-0 bg-bg-card border-b border-border-default z-50 px-4 py-3 space-y-2">
          {VERBS.map((verb) => (
            <Link
              key={verb.defaultPath}
              to={verb.defaultPath}
              onClick={() => setMobileMenuOpen(false)}
              className="block text-sm text-text-secondary py-1"
            >
              {verb.label}
            </Link>
          ))}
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
