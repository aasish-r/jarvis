interface Props {
  totalBlocks: number;
  resolvedCount: number;
  onApproveAll: () => void;
  onRejectAll: () => void;
  /** A suggested-plan write is in flight; the bulk write is single-flight. */
  isApproving?: boolean;
}

export function BulkApproveBar({
  totalBlocks,
  resolvedCount,
  onApproveAll,
  onRejectAll,
  isApproving = false,
}: Props) {
  const pendingCount = totalBlocks - resolvedCount;
  const acceptedCount = resolvedCount; // resolved = accepted + rejected; display as "accepted" count

  return (
    <div
      className="sticky top-0 z-10 rounded-md h-[44px] flex items-center px-3 mx-2 mt-1 backdrop-blur-sm"
      style={{
        background:
          "linear-gradient(to right, rgba(200,155,99,0.08), rgba(200,155,99,0.03))",
        border: "1px solid var(--color-accent-gold-pale)",
        animation: "slideInFromTop 200ms ease-out",
      }}
      role="toolbar"
      aria-label="Suggested plan actions"
      data-testid="bulk-approve-bar"
    >
      <style>{`
        @keyframes slideInFromTop {
          from { transform: translateY(-100%); opacity: 0; }
          to { transform: translateY(0); opacity: 1; }
        }
        @media (prefers-reduced-motion: reduce) {
          @keyframes slideInFromTop {
            from { opacity: 1; transform: none; }
            to { opacity: 1; transform: none; }
          }
        }
      `}</style>

      {/* Left: text */}
      <span className="text-xs text-text-primary">
        <strong>
          {pendingCount} block{pendingCount !== 1 ? "s" : ""}
        </strong>{" "}
        suggested from your board
      </span>

      {/* Center: counter pill */}
      <span
        className="ml-auto mr-3 text-label font-medium bg-accent-gold/10 text-accent-gold rounded-full px-2 py-0.5"
        aria-live="polite"
      >
        {acceptedCount}/{totalBlocks} accepted
      </span>

      {/* Right: buttons */}
      <button
        type="button"
        onClick={onApproveAll}
        disabled={isApproving}
        aria-busy={isApproving || undefined}
        className="bg-accent-gold text-white text-xs font-medium px-3 py-1 rounded hover:opacity-90 transition-opacity disabled:cursor-not-allowed disabled:opacity-50"
      >
        Approve All
      </button>
      <button
        type="button"
        onClick={onRejectAll}
        className="text-text-muted text-xs hover:text-accent-red ml-2 transition-colors"
      >
        Reject All
      </button>
    </div>
  );
}
