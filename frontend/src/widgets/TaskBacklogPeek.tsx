interface Props {
  data: Record<string, unknown>;
}

interface OldestOverdue {
  title: string;
  days_overdue: number;
}

export function TaskBacklogPeek({ data }: Props) {
  const unscheduled = (data["unscheduled"] as number | undefined) ?? 0;
  const overdue = (data["overdue"] as number | undefined) ?? 0;
  const oldest = data["oldest_overdue"] as OldestOverdue | null | undefined;

  if (unscheduled === 0 && overdue === 0) {
    return <p className="text-text-dim italic text-xs">No backlog — nice.</p>;
  }

  return (
    <div className="space-y-1.5">
      <p className="text-xs text-text-secondary leading-relaxed">
        {unscheduled} unscheduled
        {overdue > 0 ? ` · ${overdue} overdue` : ""}
      </p>
      {oldest && (
        <p className="text-[11px] text-text-dim italic">
          Oldest: "{oldest.title}" ({oldest.days_overdue}d)
        </p>
      )}
    </div>
  );
}
