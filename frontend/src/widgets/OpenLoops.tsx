interface Props {
  data: Record<string, unknown>;
}

export function OpenLoops({ data }: Props) {
  const items = data["items"] as string[] | undefined;
  if (!items || items.length === 0)
    return <p className="text-text-dim italic text-xs">No open loops</p>;
  return (
    <ul className="space-y-1.5">
      {items.map((item, i) => (
        <li key={i} className="text-xs text-text-secondary leading-relaxed">
          {item}
        </li>
      ))}
    </ul>
  );
}
