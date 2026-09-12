import type { FitnessDashboard } from "../types/fitness";
import type { UserProfile } from "../types/profile";

const KCAL_PER_KG_FAT = 7700;

function kgOff(remainingWeek: number): string {
  const kg = Math.round((remainingWeek / KCAL_PER_KG_FAT) * 10) / 10;
  return kg.toString();
}

export function pickNotice(
  dashboard: FitnessDashboard,
  profile: UserProfile,
): string {
  if (!profile.is_complete) {
    return "Set up your profile to see your daily kcal target →";
  }

  const { kcal, meals } = dashboard;

  if (meals.length === 0 && kcal.consumed === 0) {
    return "No meals yet today. What have you eaten so far?";
  }

  // Goal kind: weight-gain when deficit_week_needed is set and negative.
  const isGain =
    profile.primary_goal_id !== null &&
    kcal.deficit_week_needed !== null &&
    kcal.deficit_week_needed < 0;

  // No active weight goal → maintenance.
  if (!profile.primary_goal_id || kcal.deficit_week_needed === null) {
    if (kcal.target === null)
      return "Set up your profile to see your daily kcal target →";
    if ((kcal.deficit_today ?? 0) >= 0) {
      return `Maintenance at ${kcal.target} kcal — ${kcal.deficit_today} under today (net).`;
    }
    return `Maintenance at ${kcal.target} kcal — ${Math.abs(kcal.deficit_today ?? 0)} over today (net).`;
  }

  if (isGain) {
    if ((kcal.deficit_today ?? 0) <= 0) {
      const surplus = Math.abs(kcal.deficit_today ?? 0);
      return `Surplus of ${surplus} today (net) — moving toward your goal.`;
    }
    return `You're ${kcal.deficit_today} kcal short of your surplus today (net).`;
  }

  // Weight-loss goal
  const weekDone =
    kcal.deficit_week_cum >= (kcal.deficit_week_needed ?? Infinity);
  if (weekDone) return "You've hit this week's deficit. The rest is bonus.";

  if ((kcal.deficit_today ?? 0) < 0) {
    const over = Math.abs(kcal.deficit_today ?? 0);
    return `You're ${over} kcal over today (net). Tomorrow resets — the week still has room.`;
  }

  const remaining = (kcal.deficit_week_needed ?? 0) - kcal.deficit_week_cum;
  return `You're ${kcal.deficit_today} kcal under today (net). ${remaining} more this week will put you at ${kgOff(remaining)} kg off.`;
}
