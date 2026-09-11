import { Text } from "../ui";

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
        <p className="text-micro text-text-dim mb-1">{entryDate}</p>
      )}
      <Text variant="quote" as="p">
        "{text}"
      </Text>
    </div>
  );
}
