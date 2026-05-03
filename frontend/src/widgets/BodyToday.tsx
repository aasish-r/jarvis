interface Props {
  data: Record<string, unknown>;
}

export function BodyToday({ data }: Props) {
  const entries = data["entries"] as
    | Array<{ label: string; value: string }>
    | undefined;
  if (!entries || entries.length === 0)
    return <p className="text-text-dim italic text-xs">Nothing logged yet</p>;
  return (
    <div className="space-y-1">
      {entries.map((e) => (
        <div key={e.label} className="flex justify-between text-xs">
          <span className="text-text-muted">{e.label}</span>
          <span className="text-text-secondary">{e.value}</span>
        </div>
      ))}
    </div>
  );
}
