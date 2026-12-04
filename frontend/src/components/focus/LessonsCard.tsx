import type { FocusLesson } from "../../types/mental";
import { Card, EmptyState, SectionLabel, Text } from "../../ui";

function savedOn(iso: string): string {
  return iso.slice(0, 10);
}

/** Focus Lessons with when and where they were saved (AC17). */
export function LessonsCard({ lessons }: { lessons: FocusLesson[] }) {
  return (
    <Card
      as="section"
      aria-label="What works for you"
      data-testid="focus-lessons"
    >
      <SectionLabel as="h2">What works for you</SectionLabel>
      {lessons.length === 0 ? (
        <EmptyState className="mt-2">
          Nothing kept yet. When a week&apos;s change holds, you can keep it
          here.
        </EmptyState>
      ) : (
        <ul className="mt-2 space-y-3">
          {lessons.map((l) => (
            <li key={l.id}>
              <Text variant="body-strong" className="block">
                {l.text}
              </Text>
              {l.quote && (
                <Text variant="quote" className="block">
                  “{l.quote}”
                </Text>
              )}
              <Text variant="muted" className="tabular-nums">
                Saved {savedOn(l.saved_at)}
                {l.saved_from ? ` · ${l.saved_from}` : ""}
              </Text>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
