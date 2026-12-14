interface Props {
  onAccept: () => void;
  onReject: () => void;
  visible: boolean;
  /**
   * Lock both decisions while a suggested-plan write is in flight. Locking
   * (rather than hiding) keeps the control's meaning visible and makes the
   * single-flight rule legible; the hook enforces it as well.
   */
  disabled?: boolean;
  /**
   * `vertical` is a 52px column that needs a tall block; `horizontal` is a
   * 24px-tall row that stays inside short blocks so the controls are never
   * clipped by the ghost block's own bounds.
   */
  orientation?: "vertical" | "horizontal";
}

export function AcceptRejectControls({
  onAccept,
  onReject,
  visible,
  disabled = false,
  orientation = "vertical",
}: Props) {
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  return (
    <div
      data-testid="accept-reject-controls"
      className={`absolute right-2 top-1/2 -translate-y-1/2 flex ${
        orientation === "horizontal" ? "flex-row" : "flex-col"
      } gap-1 pointer-coarse:gap-5`}
      style={{
        opacity: visible ? 1 : 0,
        transition: prefersReducedMotion ? "none" : "opacity 150ms ease",
        pointerEvents: visible ? "auto" : "none",
      }}
      // The ghost block itself starts a move drag on pointer down; a control
      // tap must decide (accept/reject), never move the suggestion.
      onPointerDown={(event) => event.stopPropagation()}
    >
      {/* Accept button */}
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onAccept();
        }}
        disabled={disabled}
        className="relative w-6 h-6 rounded-full bg-bg-card after:absolute after:content-[''] pointer-coarse:after:-inset-[10px] border border-border-default flex items-center justify-center hover:border-accent-umber hover:bg-accent-gold-pale transition-all disabled:cursor-not-allowed disabled:opacity-50"
        style={{
          transition: prefersReducedMotion
            ? "none"
            : "border-color 150ms ease, background-color 150ms ease, transform 150ms ease",
        }}
        onMouseEnter={(e) => {
          if (!prefersReducedMotion && !disabled) {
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
        disabled={disabled}
        className="relative w-6 h-6 rounded-full bg-bg-card after:absolute after:content-[''] pointer-coarse:after:-inset-[10px] border border-border-default flex items-center justify-center hover:border-accent-red hover:bg-danger-bg transition-all disabled:cursor-not-allowed disabled:opacity-50"
        style={{
          transition: prefersReducedMotion
            ? "none"
            : "border-color 150ms ease, background-color 150ms ease, transform 150ms ease",
        }}
        onMouseEnter={(e) => {
          if (!prefersReducedMotion && !disabled) {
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
