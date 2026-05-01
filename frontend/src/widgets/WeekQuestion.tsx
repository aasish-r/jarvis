interface Props {
  data: Record<string, unknown>;
}

export function WeekQuestion({ data }: Props) {
  const question = data["question"] as string | undefined;
  if (!question) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <p className="font-serif text-xs italic text-text-secondary leading-relaxed">
      {question}
    </p>
  );
}
