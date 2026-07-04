interface Props {
  category: string;
  currentMinutes: number;
  targetMinutes: number;
}

export function TimeBudgetBar({
  category,
  currentMinutes,
  targetMinutes,
}: Props) {
  const currentHours = Math.floor(currentMinutes / 60);
  const currentMins = Math.round(currentMinutes % 60);
  const targetHours = Math.floor(targetMinutes / 60);

  const currentLabel =
    currentMins > 0 ? `${currentHours}h ${currentMins}m` : `${currentHours}h`;
  const targetLabel = `${targetHours}h`;

  const percent =
    targetMinutes > 0
      ? Math.min(100, (currentMinutes / targetMinutes) * 100)
      : 0;
  const isOver = currentMinutes > targetMinutes;

  return (
    <div className="px-3 py-2 border-b border-border-subtle">
      <div className="text-[11px] text-text-primary mb-1">
        {category}: {currentLabel} / {targetLabel}
      </div>
      <div className="h-1 rounded-full bg-border-default overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${isOver ? "bg-accent-red" : "bg-accent-gold"}`}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
