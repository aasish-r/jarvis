interface Props {
  violations: Array<{ constraint: string; detail: string }>;
  message: string | undefined;
  onRetry: () => void;
  onDismiss: () => void;
}

export function PlanErrorCard({
  violations,
  message,
  onRetry,
  onDismiss,
}: Props) {
  const bodyText =
    violations.length > 0
      ? `Couldn't create a valid schedule -- ${violations[0].detail}. You can schedule manually or try again.`
      : message ||
        "Something went wrong generating your plan. Try again in a moment.";

  return (
    <div
      className="max-w-[400px] mx-auto mt-8 bg-bg-card rounded-lg p-4 relative"
      style={{
        border: "1px solid var(--color-accent-red)",
        borderLeftWidth: 3,
      }}
      role="alert"
    >
      {/* Dismiss X button */}
      <button
        type="button"
        onClick={onDismiss}
        className="absolute top-2 right-2 w-4 h-4 flex items-center justify-center text-text-dim hover:text-text-primary transition-colors"
        aria-label="Dismiss error"
      >
        <svg
          width="10"
          height="10"
          viewBox="0 0 10 10"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
        >
          <line x1="2" y1="2" x2="8" y2="8" />
          <line x1="8" y1="2" x2="2" y2="8" />
        </svg>
      </button>

      {/* Warning icon + heading */}
      <div className="flex items-start gap-2">
        {/* Warning triangle */}
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          className="shrink-0 mt-0.5"
        >
          <path
            d="M8 1L15 14H1L8 1Z"
            stroke="var(--color-accent-red)"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <line
            x1="8"
            y1="6"
            x2="8"
            y2="9"
            stroke="var(--color-accent-red)"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
          <circle cx="8" cy="11.5" r="0.75" fill="var(--color-accent-red)" />
        </svg>

        <div className="flex-1 min-w-0">
          <h3 className="text-[13px] font-medium text-text-primary">
            Plan generation failed
          </h3>
          <p className="text-[11px] text-text-secondary mt-1 leading-relaxed">
            {bodyText}
          </p>
        </div>
      </div>

      {/* Try again button */}
      <div className="mt-3">
        <button
          type="button"
          onClick={onRetry}
          className="text-[11px] font-medium text-accent-gold border border-accent-gold-pale rounded px-3 py-1 hover:bg-[rgba(200,155,99,0.08)] transition-colors"
        >
          Try again
        </button>
      </div>
    </div>
  );
}
