interface Props {
  onClick: () => void;
  isGenerating: boolean;
  hasProposal: boolean;
}

export function PlanMyDayButton({ onClick, isGenerating, hasProposal }: Props) {
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (isGenerating) {
    return (
      <button
        type="button"
        disabled
        className="w-full py-2.5 px-4 rounded-md bg-accent-gold text-white text-[13px] font-medium flex items-center justify-center opacity-50 cursor-not-allowed"
      >
        {/* 14px spinner */}
        <div
          className="w-3.5 h-3.5 rounded-full border-2 border-white/30 border-t-white"
          style={{
            animation: prefersReducedMotion
              ? "none"
              : "spin 800ms linear infinite",
          }}
        />
      </button>
    );
  }

  if (hasProposal) {
    return (
      <button
        type="button"
        onClick={onClick}
        className="w-full py-2.5 px-4 rounded-md border border-accent-gold-pale text-accent-gold bg-transparent text-[13px] font-medium hover:bg-[rgba(200,155,99,0.08)] transition-colors"
        style={{
          transition: prefersReducedMotion
            ? "none"
            : "background-color 200ms ease",
        }}
      >
        &#8635; Replan
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full py-2.5 px-4 rounded-md bg-accent-gold text-white text-[13px] font-medium transition-all"
      style={{
        transition: prefersReducedMotion
          ? "none"
          : "transform 200ms ease, box-shadow 200ms ease",
      }}
      onMouseEnter={(e) => {
        if (!prefersReducedMotion) {
          (e.currentTarget as HTMLElement).style.transform = "translateY(-1px)";
          (e.currentTarget as HTMLElement).style.boxShadow =
            "0 4px 12px rgba(200, 155, 99, 0.25)";
        }
      }}
      onMouseLeave={(e) => {
        (e.currentTarget as HTMLElement).style.transform = "translateY(0)";
        (e.currentTarget as HTMLElement).style.boxShadow = "none";
      }}
    >
      &#10022; Plan my day
    </button>
  );
}
