interface Props {
  summary: string;
}

export function StrategyCard({ summary }: Props) {
  return (
    <div
      className="rounded-md p-3 mb-4 border border-accent-gold-pale bg-[rgba(200,155,99,0.04)]"
    >
      <div className="text-[11px] uppercase tracking-wider text-accent-gold font-medium mb-1">
        &#10022; Day Strategy
      </div>
      <p className="text-[12px] font-normal text-text-primary leading-relaxed">
        {summary}
      </p>
    </div>
  );
}
