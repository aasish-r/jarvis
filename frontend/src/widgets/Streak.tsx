interface Props {
  data: Record<string, unknown>;
}

export function Streak({ data }: Props) {
  const text = data["text"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return <p className="text-xs text-text-secondary">{text}</p>;
}
