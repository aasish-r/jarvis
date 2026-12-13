import type { DailyReflection as DailyReflectionData } from "../types/journal";
import { Heading, Text } from "../ui";

export function DailyReflection({
  reflection,
}: {
  reflection: DailyReflectionData;
}) {
  return (
    <section className="mt-6">
      <Heading as="h3" variant="rail">
        Your day
      </Heading>
      <Text variant="body" as="p" className="mt-2">
        {reflection.narrative}
      </Text>
      <Text variant="body" as="p" className="mt-3 italic">
        {reflection.reflection_question}
      </Text>
    </section>
  );
}
