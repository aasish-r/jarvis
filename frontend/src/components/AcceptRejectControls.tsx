interface Props {
  onAccept: () => void;
  onReject: () => void;
  visible: boolean;
}

export function AcceptRejectControls({ onAccept, onReject, visible }: Props) {
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  return (
    <div
      className="absolute right-2 top-1/2 -translate-y-1/2 flex flex-col gap-1"
      style={{
        opacity: visible ? 1 : 0,
        transition: prefersReducedMotion ? "none" : "opacity 150ms ease",
        pointerEvents: visible ? "auto" : "none",
      }}
    >
      {/* Accept button */}
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onAccept();
        }}
        className="w-6 h-6 rounded-full bg-bg-card border border-border-default flex items-center justify-center hover:border-accent-gold hover:bg-accent-gold-pale transition-all"
        style={{
          transition: prefersReducedMotion
            ? "none"
            : "border-color 150ms ease, background-color 150ms ease, transform 150ms ease",
        }}
        onMouseEnter={(e) => {
          if (!prefersReducedMotion) {
            (e.currentTarget as HTMLElement).style.transform = "scale(1.1)";
          }
        }}
        onMouseLeave={(e) => {
          (e.currentTarget as HTMLElement).style.transform = "scale(1)";
        }}
        aria-label="Accept"
      >
        <svg
          width="12"
          height="12"
          viewBox="0 0 12 12"
          fill="none"
          stroke="#22c55e"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <polyline points="2,6 5,9 10,3" />
        </svg>
      </button>

      {/* Reject button */}
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onReject();
        }}
        className="w-6 h-6 rounded-full bg-bg-card border border-border-default flex items-center justify-center hover:border-accent-red hover:bg-danger-bg transition-all"
        style={{
          transition: prefersReducedMotion
            ? "none"
            : "border-color 150ms ease, background-color 150ms ease, transform 150ms ease",
        }}
        onMouseEnter={(e) => {
          if (!prefersReducedMotion) {
            (e.currentTarget as HTMLElement).style.transform = "scale(1.1)";
          }
        }}
        onMouseLeave={(e) => {
          (e.currentTarget as HTMLElement).style.transform = "scale(1)";
        }}
        aria-label="Reject"
      >
        <svg
          width="10"
          height="10"
          viewBox="0 0 10 10"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          className="text-accent-red"
        >
          <line x1="2" y1="2" x2="8" y2="8" />
          <line x1="8" y1="2" x2="2" y2="8" />
        </svg>
      </button>
    </div>
  );
}
