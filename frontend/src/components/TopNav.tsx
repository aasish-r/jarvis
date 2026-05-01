import { useLocation } from "react-router-dom";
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
];

export function TopNav({ userName, onLogout, bellSlot }: Props) {
  const location = useLocation();

  return (
    <header className="h-14 bg-bg-card border-b border-border-subtle px-8 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-6">
        <span className="font-serif text-sm font-medium tracking-tight text-text-primary">
          Jarvis
        </span>
        <nav className="flex items-center gap-4">
          {VERBS.map((verb) => (
            <VerbDropdown
              key={verb.label}
              label={verb.label}
              defaultPath={verb.defaultPath}
              items={verb.items}
              isActive={verb.matchPaths.some((p) =>
                p === "/" ? location.pathname === "/" : location.pathname.startsWith(p),
              )}
            />
          ))}
        </nav>
      </div>
      <div className="flex items-center gap-4">
        {bellSlot}
        <div className="relative group">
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
    </header>
  );
}
