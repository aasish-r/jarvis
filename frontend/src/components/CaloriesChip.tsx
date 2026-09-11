import { Chip } from "../ui";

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
    <Chip variant="gold" size="sm" className="text-micro" title={tooltip}>
      🔥 ~{calories} kcal
    </Chip>
  );
}
