interface CaloriesChipProps {
  calories: number | null;
  met: number | null;
  durationMinutes: number | null;
  source: "table" | "ai_cached" | "ai_fallback" | null;
}

export function CaloriesChip({
  calories,
  met,
  durationMinutes,
  source,
}: CaloriesChipProps) {
  if (calories === null) return null;
  const tooltip =
    met !== null && durationMinutes !== null && source !== null
      ? `~${calories} kcal · ${met} MET × ${durationMinutes} min (${source})`
      : `~${calories} kcal`;
  return (
    <span
      title={tooltip}
      className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold"
    >
      🔥 ~{calories} kcal
    </span>
  );
}
