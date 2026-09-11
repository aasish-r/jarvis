import { useSettings } from "../hooks/useSettings";

/**
 * The global trust control: whether the Assistant may perform destructive
 * actions (which still require a per-action confirmation card).
 */
export function AssistantPermissionsPanel() {
  const { settings, loading, update } = useSettings();
  const allow = settings?.allow_destructive_actions ?? false;

  return (
    <section className="mt-6 rounded-lg border border-border-default bg-bg-card p-4">
      <h2 className="mb-3 font-serif text-lg text-text-primary">Assistant</h2>
      <label className="flex items-center justify-between gap-4">
        <span className="text-sm text-text-secondary">
          Allow destructive actions
        </span>
        <input
          type="checkbox"
          role="switch"
          checked={allow}
          disabled={loading || settings === null}
          onChange={(event) => {
            void update({ allow_destructive_actions: event.target.checked });
          }}
          className="h-4 w-4 accent-accent-gold"
        />
      </label>
      <p className="mt-2 text-xs text-text-dim">
        When off, the Assistant will refuse to delete anything. When on, it
        still shows a confirmation card before any destructive action runs.
      </p>
    </section>
  );
}
