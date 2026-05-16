export type FitnessTab = "physical" | "mental";

interface Props {
  tab: FitnessTab;
  onTabChange: (t: FitnessTab) => void;
}

export function FitnessHeader({ tab, onTabChange }: Props) {
  return (
    <header className="border-b border-border-subtle pb-3 mb-6">
      <h1 className="font-serif text-2xl text-text-primary mb-2">Fitness</h1>
      <nav className="flex gap-4 text-sm">
        {(["physical", "mental"] as const).map((t) => (
          <button
            key={t}
            onClick={() => onTabChange(t)}
            className={`pb-1 capitalize ${
              tab === t
                ? "text-text-primary border-b-2 border-accent-gold"
                : "text-text-muted hover:text-text-secondary"
            }`}
          >
            {t}
          </button>
        ))}
      </nav>
    </header>
  );
}
