import type { MonthlyReflection as MonthlyReflectionData } from "../types/api";

export function MonthlyReflection({
  reflection,
}: {
  reflection: MonthlyReflectionData;
}) {
  return (
    <section className="border-t border-border-default mt-7 pt-6">
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">Your month</p>
      <p className="mt-2 font-serif text-[15px] leading-[1.7] text-text-secondary">
        {reflection.narrative}
      </p>
      <p className="mt-3 font-serif text-[15px] italic leading-[1.7] text-text-secondary">
        {reflection.reflection_question}
      </p>
    </section>
  );
}
