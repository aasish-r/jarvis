import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { useProfile } from "../hooks/useProfile";
import { todayLocalIso } from "../lib/dates";
import { pickNotice } from "../lib/jarvisNotices";
import { useLocation } from "react-router-dom";

function todayIso(): string {
  return todayLocalIso();
}

export function JarvisNotices() {
  const location = useLocation();
  const today = todayIso();
  const { data: dashboard } = useFitnessDashboard(today);
  const { profile } = useProfile();
  if (!dashboard || !profile) {
    return <p className="italic text-xs text-text-dim">…</p>;
  }
  if (location.pathname === "/fitness" && !profile.is_complete) return null;
  const line = pickNotice(dashboard, profile);
  return (
    <p className="font-serif italic text-sm text-text-secondary leading-snug">
      {line}
    </p>
  );
}
