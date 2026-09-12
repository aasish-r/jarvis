import type { MonthlyReflection as MonthlyReflectionData } from "../types/journal";
import { SectionLabel, Text } from "../ui";

export function MonthlyReflection({
  reflection,
}: {
  reflection: MonthlyReflectionData;
}) {
  return (
    <section className="border-t border-border-default mt-7 pt-6">
      <SectionLabel as="p">Your month</SectionLabel>
      <Text variant="prose" as="p" className="mt-2">
        {reflection.narrative}
      </Text>
      <Text variant="prose" as="p" className="mt-3 italic">
        {reflection.reflection_question}
      </Text>
    </section>
  );
}
