interface Props {
  data: Record<string, unknown>;
}

export function RelatedEntry({ data }: Props) {
  const text = data["text"] as string | undefined;
  const entryDate = data["date"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <div>
      {entryDate && (
        <p className="text-[9px] text-text-dim mb-1">{entryDate}</p>
      )}
      <p className="font-serif text-[11px] italic text-text-secondary leading-[1.55]">
        "{text}"
      </p>
    </div>
  );
}
