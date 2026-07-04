import { Link } from "react-router-dom";

interface Props {
  data: Record<string, unknown>;
}

interface TopDomain {
  domain: string;
  category: string;
  active_seconds: number;
}

const CATEGORY_CLASSES: Record<string, string> = {
  social: "bg-rose-100 text-rose-700",
  entertainment: "bg-amber-100 text-amber-700",
  news: "bg-sky-100 text-sky-700",
  shopping: "bg-emerald-100 text-emerald-700",
  productivity: "bg-violet-100 text-violet-700",
  other: "bg-slate-100 text-slate-700",
};

function categoryClass(category: string): string {
  return CATEGORY_CLASSES[category] ?? CATEGORY_CLASSES.other;
}

function formatMinutes(activeSeconds: number): string {
  const minutes = Math.round(activeSeconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `${h}h` : `${h}h ${m}m`;
}

function Sparkline({ values }: { values: number[] }) {
  const max = Math.max(1, ...values);
  const width = 96;
  const height = 24;
  const barWidth = width / values.length;
  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label="Browsing activity by hour"
      className="text-text-muted"
    >
      {values.map((v, i) => {
        const h = Math.max(1, (v / max) * height);
        return (
          <rect
            key={i}
            x={i * barWidth}
            y={height - h}
            width={Math.max(1, barWidth - 0.5)}
            height={h}
            fill="currentColor"
            opacity={v === 0 ? 0.15 : 0.7}
          />
        );
      })}
    </svg>
  );
}

export function WellbeingToday({ data }: Props) {
  const hasData = data["has_data"] as boolean | undefined;
  if (!hasData) {
    return (
      <div className="text-xs">
        <p className="text-text-dim italic">No browsing tracked today.</p>
        <Link
          to="/settings"
          className="text-text-muted hover:text-text-primary text-[11px] underline-offset-2 hover:underline"
        >
          Set up tracking
        </Link>
      </div>
    );
  }

  const activeSeconds = (data["active_seconds"] as number | undefined) ?? 0;
  const topDomains = (data["top_domains"] as TopDomain[] | undefined) ?? [];
  const byHour = (data["by_hour"] as number[] | undefined) ?? [];

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-base font-medium text-text-primary tabular-nums">
          {formatMinutes(activeSeconds)}
        </span>
        {byHour.length > 0 && <Sparkline values={byHour} />}
      </div>
      {topDomains.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {topDomains.map((d) => (
            <span
              key={d.domain}
              className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] ${categoryClass(d.category)}`}
              title={`${d.category} · ${formatMinutes(d.active_seconds)}`}
            >
              <span className="font-medium">{d.domain}</span>
              <span className="opacity-70">
                {formatMinutes(d.active_seconds)}
              </span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
