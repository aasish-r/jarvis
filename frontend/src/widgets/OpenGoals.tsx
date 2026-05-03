interface Props {
  data: Record<string, unknown>;
}

export function OpenGoals({ data }: Props) {
  const goals = data["goals"] as
    | Array<{ name: string; summary: string }>
    | undefined;
  if (!goals || goals.length === 0)
    return <p className="text-text-dim italic text-xs">No active goals</p>;
  return (
    <div className="space-y-2">
      {goals.map((g) => (
        <div key={g.name}>
          <p className="text-xs text-text-primary font-medium">{g.name}</p>
          <p className="text-[11px] text-text-dim">{g.summary}</p>
        </div>
      ))}
    </div>
  );
}
