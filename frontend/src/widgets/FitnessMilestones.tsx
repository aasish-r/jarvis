import { useMilestones } from "../hooks/useMilestones";

function relative(dateStr: string): string {
  const d = new Date(dateStr);
  const days = Math.round((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 7) return `${days}d ago`;
  if (days < 30) return `${Math.floor(days / 7)}w ago`;
  return `${Math.floor(days / 30)}mo ago`;
}

export function FitnessMilestones() {
  const { data } = useMilestones(20);
  if (!data) return <p className="italic text-xs text-text-dim">…</p>;
  const last3 = data.milestones.slice(0, 3);
  if (last3.length === 0) {
    return (
      <p className="italic text-xs text-text-dim">Milestones show up here.</p>
    );
  }
  return (
    <ul className="space-y-1 text-xs">
      {last3.map((m) => (
        <li key={m.id} className="flex justify-between">
          <span className="text-text-secondary">{m.title}</span>
          <span className="text-text-muted">{relative(m.date)}</span>
        </li>
      ))}
    </ul>
  );
}
