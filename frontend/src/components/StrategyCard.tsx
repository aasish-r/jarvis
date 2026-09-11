interface Props {
  summary: string;
}

export function StrategyCard({ summary }: Props) {
  return (
    <div className="rounded-md p-3 mb-4 border border-accent-gold-pale bg-accent-gold/5">
      <div className="text-label uppercase tracking-wider text-accent-gold font-medium mb-1">
        &#10022; Day Strategy
      </div>
      <p className="text-xs font-normal text-text-primary leading-relaxed">
        {summary}
      </p>
    </div>
  );
}
