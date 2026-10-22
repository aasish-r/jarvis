import type { DailyReflection as DailyReflectionData } from "../types/journal";
import { SectionLabel, Text } from "../ui";

export function DailyReflection({
  reflection,
}: {
  reflection: DailyReflectionData;
}) {
  return (
    <section className="border-t border-border-default mt-7 pt-6">
      <SectionLabel as="p">Your day</SectionLabel>
      <Text variant="prose" as="p" className="mt-2">
        {reflection.narrative}
      </Text>
      <Text variant="prose" as="p" className="mt-3 italic">
        {reflection.reflection_question}
      </Text>
    </section>
  );
}
