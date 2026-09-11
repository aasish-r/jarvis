import { Text } from "../ui";

interface Props {
  data: Record<string, unknown>;
}

export function Yesterday({ data }: Props) {
  const text = data["text"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <Text variant="quote" as="p">
      "{text}"
    </Text>
  );
}
