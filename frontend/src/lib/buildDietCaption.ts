import type { KcalPoint } from "../types/fitness";

const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export interface DietCaption {
  text: string;
  aside: string;
  empty: boolean;
}

export function buildDietCaption(points: KcalPoint[]): DietCaption {
  const pointsWithLog = points.filter((p) => p.kcal > 0);
  if (pointsWithLog.length === 0) {
    return {
      text: "Calories show up here once you log a meal.",
      aside: "",
      empty: true,
    };
  }

  let runningDelta = 0;
  let worst: { date: string; over: number } | null = null;
  for (const p of pointsWithLog) {
    if (p.target === null) continue;
    const delta = p.target - p.kcal;
    runningDelta += delta;
    if (delta < 0) {
      const over = -delta;
      if (worst === null || over > worst.over) {
        worst = { date: p.date, over };
      }
    }
  }

  const direction = runningDelta >= 0 ? "under" : "over";
  const magnitude = Math.abs(Math.round(runningDelta));
  const text = `Ate ${direction} target by ${magnitude.toLocaleString()} kcal across the week`;

  let aside = "";
  if (worst) {
    const day = SHORT_DAYS[new Date(worst.date).getUTCDay()];
    aside = `(${day} went over by ${Math.round(worst.over)})`;
  }

  return { text, aside, empty: false };
}
