import type {
  DailyReflection as DailyReflectionData,
  MonthlyReflection as MonthlyReflectionData,
  WeeklySummary,
} from "../types/journal";
import { Heading } from "../ui";
import { DailyReflection } from "./DailyReflection";
import { MonthlyReflection } from "./MonthlyReflection";
import { WeeklyReflection } from "./WeeklyReflection";

/**
 * The one "Reflections" region under the entry: the day's, the week's and the
 * month's reflections that exist, each with its own subheading and no card
 * around it. Nothing renders when none exists.
 */
export function JournalReflections({
  daily,
  weekly,
  monthly,
}: {
  daily?: DailyReflectionData | null;
  weekly?: WeeklySummary | null;
  monthly?: MonthlyReflectionData | null;
}) {
  if (!daily && !weekly && !monthly) return null;
  return (
    <section
      aria-labelledby="journal-reflections"
      data-testid="journal-reflections"
      className="mt-8 border-t border-border-default pt-6"
    >
      <Heading as="h2" variant="section" id="journal-reflections">
        Reflections
      </Heading>
      {daily ? <DailyReflection reflection={daily} /> : null}
      {weekly ? <WeeklyReflection reflection={weekly} /> : null}
      {monthly ? <MonthlyReflection reflection={monthly} /> : null}
    </section>
  );
}
