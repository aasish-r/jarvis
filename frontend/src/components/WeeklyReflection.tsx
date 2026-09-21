import type { WeeklySummary } from "../types/journal";
import { SectionLabel, Text } from "../ui";

export function WeeklyReflection({
  reflection,
}: {
  reflection: WeeklySummary;
}) {
  return (
    <section className="border-t border-border-default mt-7 pt-6">
      <SectionLabel as="p">Your week</SectionLabel>
      <Text variant="prose" as="p" className="mt-2">
        {reflection.narrative}
      </Text>

      {(reflection.patterns.length > 0 ||
        (reflection.wins?.length ?? 0) > 0 ||
        reflection.promises.length > 0) && (
        <div className="mt-3 space-y-3 text-sm leading-relaxed text-text-secondary">
          {reflection.patterns.length > 0 && (
            <ul className="list-disc space-y-1 pl-5">
              {reflection.patterns.map((pattern, index) => (
                <li key={`pattern-${index}`}>{pattern.observation}</li>
              ))}
            </ul>
          )}
          {(reflection.wins?.length ?? 0) > 0 && (
            <div>
              <SectionLabel as="p">Done that week</SectionLabel>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {reflection.wins?.map((win, index) => (
                  <li key={`win-${index}`}>{win}</li>
                ))}
              </ul>
            </div>
          )}
          {reflection.promises.length > 0 && (
            <div>
              <SectionLabel as="p">Planned next, not yet done</SectionLabel>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {reflection.promises.map((promise, index) => (
                  <li key={`promise-${index}`}>{promise.text}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {reflection.wellbeing_week && (
        <div className="mt-4 text-xs leading-relaxed text-text-dim">
          {reflection.wellbeing_week.by_category.length > 0 && (
            <p>
              {reflection.wellbeing_week.by_category.map((category) => (
                <span key={category.category} className="mr-3">
                  <span className="text-text-secondary">
                    {category.category}
                  </span>{" "}
                  · {Math.floor(category.active_seconds / 60)}m
                </span>
              ))}
            </p>
          )}
          {reflection.wellbeing_week.top_distractions.length > 0 && (
            <p className="mt-1">
              {reflection.wellbeing_week.top_distractions.map((distraction) => (
                <span key={distraction.domain} className="mr-3">
                  <span className="text-text-secondary">
                    {distraction.domain}
                  </span>{" "}
                  · {distraction.minutes}m
                </span>
              ))}
            </p>
          )}
        </div>
      )}

      <Text variant="prose" as="p" className="mt-3 italic">
        {reflection.reflection_question}
      </Text>
    </section>
  );
}
