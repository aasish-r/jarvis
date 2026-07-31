import type { WeeklySummary } from "../types/api";

export function WeeklyReflection({
  reflection,
}: {
  reflection: WeeklySummary;
}) {
  return (
    <section className="border-t border-border-default mt-7 pt-6">
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">Your week</p>
      <p className="mt-2 font-serif text-[15px] leading-[1.7] text-text-secondary">
        {reflection.narrative}
      </p>

      {(reflection.patterns.length > 0 ||
        (reflection.wins?.length ?? 0) > 0 ||
        reflection.promises.length > 0) && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm leading-[1.6] text-text-secondary">
          {reflection.patterns.map((pattern, index) => (
            <li key={`pattern-${index}`}>{pattern.observation}</li>
          ))}
          {reflection.wins?.map((win, index) => (
            <li key={`win-${index}`}>{win}</li>
          ))}
          {reflection.promises.map((promise, index) => (
            <li key={`promise-${index}`}>{promise.text}</li>
          ))}
        </ul>
      )}

      {reflection.wellbeing_week && (
        <div className="mt-4 text-xs leading-[1.6] text-text-dim">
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

      <p className="mt-3 font-serif text-[15px] italic leading-[1.7] text-text-secondary">
        {reflection.reflection_question}
      </p>
    </section>
  );
}
