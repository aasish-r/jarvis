interface Props {
  data: Record<string, unknown>;
}

export function Yesterday({ data }: Props) {
  const text = data["text"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <p className="font-serif text-[11px] italic text-text-secondary leading-[1.55]">
      "{text}"
    </p>
  );
}
