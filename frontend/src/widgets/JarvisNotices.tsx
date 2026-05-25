import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { useProfile } from "../hooks/useProfile";
import { todayLocalIso } from "../lib/dates";
import { pickNotice } from "../lib/jarvisNotices";

function todayIso(): string {
  return todayLocalIso();
}

export function JarvisNotices() {
  const today = todayIso();
  const { data: dashboard } = useFitnessDashboard(today);
  const { profile } = useProfile();
  if (!dashboard || !profile) {
    return <p className="italic text-xs text-text-dim">…</p>;
  }
  const line = pickNotice(dashboard, profile);
  return (
    <p className="font-serif italic text-sm text-text-secondary leading-snug">
      {line}
    </p>
  );
}
