import { useState } from "react";
import { Button, Card, Heading, Text } from "../../ui";
import type { HealthCardData, HealthFooterLink } from "../../types/healthPage";
import { HealthCardChartView } from "./HealthCardChart";
import { ConditionEpisodes } from "./ConditionEpisodes";
import { ConditionNotes } from "./ConditionNotes";
import { HealthChartDialog } from "./HealthChartDialog";
import { HealthCardMenu } from "./HealthCardMenu";

/**
 * One card shape for everything on the Health page (#555): title + latest value
 * + ⋯ menu, one sentence, one chart with its range named, a footer.
 *
 * The Health page passes `card` and the callbacks (`onArchive`, and for a
 * condition `onDone` and `onDelete`). `episodes:<id>` opens Episodes ▾ (a condition's episodes, with edit, delete and merge);
 * other links (visit brief, goal) go to `onFooterLink`.
 */
export interface HealthCardProps {
  card: HealthCardData;
  /** Archive from the ⋯ menu (the "Hidden:" line). Absent for a read-only viewer. */
  onArchive?: () => void;
  /** Conditions only: Done (the "Resolved:" line) and Delete (Undo toast). */
  onDone?: () => void;
  onDelete?: () => void;
  /** A footer item with a link was chosen (visit brief, goal). */
  onFooterLink?: (link: HealthFooterLink) => void;
  /**
   * The day picked in the week strip (ISO, #581). Every chart whose range covers
   * it marks it; without it, today is marked. A `day_meals` / `day_workouts`
   * footer link is plain text: the Day card lists those.
   */
  day?: string;
}

const EPISODES_PREFIX = "episodes:";

function GoalFooter({ goal }: { goal: NonNullable<HealthCardData["goal"]> }) {
  const parts = [
    goal.progress,
    goal.pace === "on"
      ? "On pace"
      : goal.pace === "behind"
        ? "Behind pace"
        : null,
    ...goal.habits.map((h) => `${h.title} ${h.done}/${h.planned} this week`),
  ].filter((p): p is string => Boolean(p));
  if (parts.length === 0) return null;
  return (
    <Text variant="label" tone="secondary" data-testid="goal-footer">
      {parts.join(" · ")}
    </Text>
  );
}

export function HealthCard({
  card,
  onArchive,
  onDone,
  onDelete,
  onFooterLink,
  day,
}: HealthCardProps) {
  const [episodesOpen, setEpisodesOpen] = useState(false);
  const [chartOpen, setChartOpen] = useState(false);

  const openLink = (link: HealthFooterLink) => {
    if (link === "day_meals" || link === "day_workouts") {
      return;
    }
    if (link.startsWith(EPISODES_PREFIX)) {
      setEpisodesOpen((open) => !open);
    } else {
      onFooterLink?.(link);
    }
  };

  const episodesItem = card.footer.find((f) =>
    f.link?.startsWith(EPISODES_PREFIX),
  );
  const episodesIssueId = episodesItem?.link?.slice(EPISODES_PREFIX.length);

  const isCondition = card.kind === "condition";

  return (
    <Card as="article" aria-label={card.title}>
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex min-w-0 items-baseline gap-2">
          <Heading variant="section">{card.title}</Heading>
          {card.value ? <Text variant="body">{card.value}</Text> : null}
        </div>
        {onArchive ? (
          <HealthCardMenu
            title={card.title}
            onArchive={onArchive}
            onDone={isCondition ? onDone : undefined}
            onDelete={isCondition ? onDelete : undefined}
          />
        ) : null}
      </div>
      {card.sentence ? (
        <Text variant="body" tone="secondary">
          {card.sentence}
        </Text>
      ) : null}
      {card.chart ? (
        <HealthCardChartView
          chart={card.chart}
          title={card.title}
          day={day}
          onOpen={() => setChartOpen(true)}
        />
      ) : null}
      {isCondition && episodesIssueId ? (
        <ConditionNotes issueId={episodesIssueId} />
      ) : null}
      {card.empty_line ? (
        <Text variant="label" tone="muted">
          {card.empty_line}
        </Text>
      ) : null}
      {card.footer.length > 0 ? (
        <div className="flex flex-wrap items-center gap-x-1 text-body-sm text-text-muted">
          {card.footer.map((item, i) => {
            const isDay =
              item.link === "day_meals" || item.link === "day_workouts";
            return (
              <span key={`${item.text}-${i}`} className="inline-flex gap-1">
                {i > 0 ? <span aria-hidden> · </span> : null}
                {item.link && !isDay ? (
                  <Button
                    variant="text"
                    aria-expanded={
                      item.link.startsWith(EPISODES_PREFIX)
                        ? episodesOpen
                        : undefined
                    }
                    onClick={() => openLink(item.link as string)}
                  >
                    {item.text}
                  </Button>
                ) : (
                  <span>{item.text}</span>
                )}
              </span>
            );
          })}
        </div>
      ) : null}
      {card.goal ? <GoalFooter goal={card.goal} /> : null}
      {episodesOpen && episodesIssueId ? (
        <ConditionEpisodes issueId={episodesIssueId} />
      ) : null}
      {chartOpen && card.chart ? (
        <HealthChartDialog
          card={card}
          day={day}
          onClose={() => setChartOpen(false)}
        />
      ) : null}
    </Card>
  );
}
