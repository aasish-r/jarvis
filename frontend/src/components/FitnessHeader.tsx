export interface FitnessHeaderProps {
  tab: "physical" | "mental";
  onTabChange: (tab: "physical" | "mental") => void;
}

export function FitnessHeader({ tab, onTabChange }: FitnessHeaderProps) {
  return (
    <header className="mb-6 border-b border-border-subtle pb-3">
      <div className="flex items-center justify-between gap-4">
        <h1 className="font-serif text-2xl text-text-primary">Fitness</h1>
        <div className="inline-flex rounded-full border border-border-subtle bg-bg-card p-1 text-sm">
          {([
            ["physical", "Physical"],
            ["mental", "Mental"],
          ] as const).map(([key, label]) => (
            <button
              key={key}
              aria-pressed={tab === key}
              className={
                tab === key
                  ? "rounded-full bg-surface-strong px-3 py-1.5 text-text-primary"
                  : "rounded-full px-3 py-1.5 text-text-muted"
              }
              onClick={() => onTabChange(key)}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
      </div>
    </header>
  );
}
