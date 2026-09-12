import type { DeficitSummary } from "../types/fitness";

export interface DeficitDisplay {
  hero: string;
  subtitle: string;
  fromDiet: string;
  fromWorkouts: string;
  empty: boolean;
}

export function buildDeficitSummary(s: DeficitSummary): DeficitDisplay {
  const empty =
    s.total_kcal === 0 && s.from_diet === 0 && s.from_workouts === 0;
  const magnitude = Math.abs(Math.round(s.total_kcal));
  const direction = s.total_kcal >= 0 ? "saved" : "over";

  let subtitle: string;
  if (direction === "saved") {
    subtitle = `kcal saved`;
    if (s.fat_kg !== null) subtitle += ` · ≈ ${s.fat_kg.toFixed(2)} kg of fat`;
  } else {
    subtitle = `kcal over your weekly budget`;
  }

  return {
    hero: magnitude.toLocaleString(),
    subtitle,
    fromDiet: `${Math.round(s.from_diet).toLocaleString()} from eating less`,
    fromWorkouts: `${Math.round(s.from_workouts).toLocaleString()} from activity`,
    empty,
  };
}
