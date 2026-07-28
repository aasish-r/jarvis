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
  const tab = new URLSearchParams(location.search).get("tab");
  if (location.pathname === "/fitness" && (tab === "issues" || tab === "period")) return null;
  if (!dashboard || !profile) {
    return <p className="italic text-xs text-text-dim">…</p>;
  }
  if (location.pathname === "/fitness" && !tab && !profile.is_complete) return null;
  const line = pickNotice(dashboard, profile);
  return (
    <p className="font-serif italic text-sm text-text-secondary leading-snug">
      {line}
    </p>
  );
}
