interface Props {
  visible: boolean;
}

export function PlanLoadingOverlay({ visible }: Props) {
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (!visible) return null;

  return (
    <div
      className="absolute inset-0 z-[15] flex items-center justify-center"
      style={{
        backgroundColor: "rgba(250, 247, 242, 0.8)",
        opacity: visible ? 1 : 0,
        transition: prefersReducedMotion ? "none" : "opacity 200ms ease",
      }}
      aria-busy="true"
    >
      <div
        className="bg-bg-card rounded-lg p-6 max-w-[280px] flex flex-col items-center gap-3"
        style={{
          boxShadow: "var(--shadow-lg, 0 8px 24px rgba(45, 42, 38, 0.12))",
        }}
        role="alert"
      >
        {/* 32px spinner */}
        <div
          className="w-8 h-8 rounded-full border-4 border-border-subtle border-t-accent-gold"
          style={{
            animation: prefersReducedMotion
              ? "none"
              : "spin 800ms linear infinite",
          }}
        />
        <div className="text-center">
          <p className="text-[13px] font-medium text-text-primary">
            Planning your day...
          </p>
          <p className="text-[11px] text-text-muted mt-1">
            Analyzing tasks, calendar, and guidelines
          </p>
        </div>
      </div>
    </div>
  );
}
