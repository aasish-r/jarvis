import type { MonthlyReflection as MonthlyReflectionData } from "../types/journal";
import { Heading, Text } from "../ui";

export function MonthlyReflection({
  reflection,
}: {
  reflection: MonthlyReflectionData;
}) {
  return (
    <section className="mt-6">
      <Heading as="h3" variant="rail">
        Your month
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
