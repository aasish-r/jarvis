interface Props {
  data: Record<string, unknown>;
}

export function TaskPatterns({ data }: Props) {
  const patterns = data["patterns"] as string[] | undefined;

  if (!patterns || patterns.length === 0) {
    return <p className="text-text-dim italic text-xs">Not enough data yet.</p>;
  }

  return (
    <ul className="space-y-1.5">
      {patterns.map((p, i) => (
        <li key={i} className="text-xs text-text-secondary leading-relaxed">
          {p}
        </li>
      ))}
    </ul>
  );
}
