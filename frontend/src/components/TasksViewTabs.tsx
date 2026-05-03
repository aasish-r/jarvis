export type TasksView = "week" | "board";

interface Props {
  value: TasksView;
  onChange: (v: TasksView) => void;
}

// hidden md:flex — the board tab row is entirely hidden on viewports <768px.
// The board view itself is not built for narrow screens; the week view is
// the mobile-friendly default.
export function TasksViewTabs({ value, onChange }: Props) {
  const tabs: { key: TasksView; label: string }[] = [
    { key: "week", label: "Week view" },
    { key: "board", label: "Board view" },
  ];

  return (
    <div
      role="tablist"
      aria-label="Tasks view"
      className="hidden md:flex border-b border-border-default mb-4"
    >
      {tabs.map((t) => {
        const active = t.key === value;
        return (
          <button
            key={t.key}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.key)}
            className={`px-4 py-2 text-xs border-b-2 -mb-px transition-colors ${
              active
                ? "text-text-primary border-accent-gold font-medium"
                : "text-text-muted border-transparent hover:text-text-primary"
            }`}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}
