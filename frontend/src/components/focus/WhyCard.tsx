import type { FocusTheme, FocusWhy } from "../../types/mental";
import { Button, Card, Chip, EmptyState, SectionLabel, Text } from "../../ui";

interface Props {
  why: FocusWhy;
  onMakeChange(theme: FocusTheme): void;
  onAskJarvis(theme: FocusTheme): void;
  onMarkAsWork(trackedItemId: string): void;
}

/** "Why you opened them during focus": themes in the owner's own words (AC12). */
export function WhyCard({
  why,
  onMakeChange,
  onAskJarvis,
  onMarkAsWork,
}: Props) {
  return (
    <Card
      as="section"
      aria-label="Why you opened them during focus"
      data-testid="focus-why"
    >
      <SectionLabel as="h2">Why you opened them during focus</SectionLabel>
      {why.themes.length === 0 ? (
        <EmptyState className="mt-2">
          {why.answer_count} of {why.min_answers} answers so far. Themes appear
          once there are enough to see a pattern.
        </EmptyState>
      ) : (
        <ul className="mt-2 space-y-3">
          {why.themes.map((theme) => {
            const idea = theme.idea;
            return (
              <li key={theme.label} className="space-y-1">
                <div className="flex items-baseline gap-2">
                  <Text variant="body-strong">{theme.label}</Text>
                  <Chip className="tabular-nums">{theme.count}</Chip>
                </div>
                <Text variant="quote" className="block">
                  “{theme.example_quote}”
                </Text>
                {idea && (
                  <div className="flex flex-wrap items-center gap-3">
                    <Text variant="muted">{idea.text}</Text>
                    <Button
                      variant="gold-outline"
                      size="sm"
                      onClick={() =>
                        idea.action === "mark_as_work" && idea.tracked_item_id
                          ? onMarkAsWork(idea.tracked_item_id)
                          : idea.action === "ask_jarvis"
                            ? onAskJarvis(theme)
                            : onMakeChange(theme)
                      }
                    >
                      {idea.action === "mark_as_work"
                        ? "Mark as work"
                        : idea.action === "ask_jarvis"
                          ? "Ask Jarvis"
                          : "Make this next week's change"}
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
