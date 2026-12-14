import { useState } from "react";
import { Button, Card, Heading, LoadingText, Text } from "../../ui";
import { useFitnessDashboard } from "../../hooks/useFitnessDashboard";
import { useMealsByDate } from "../../hooks/useMealsByDate";
import { addDays, todayLocalIso } from "../../lib/dates";
import type { HealthCardData, HealthFooterLink } from "../../types/healthPage";
import { DayMealsList } from "../DayMealsList";
import { DayWorkoutsList } from "../DayWorkoutsList";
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
 * condition `onDone` and `onDelete`). `day_meals` and
 * `day_workouts` footer links open Day ▾ inside the card, and `episodes:<id>`
 * opens Episodes ▾ (a condition's episodes, with edit, delete and merge);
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
   * The day picked in the week strip (ISO, #581). Charts mark it; until #581 T5
   * lands it is accepted and not yet used.
   */
  day?: string;
}

type DayPanel = "day_meals" | "day_workouts";

const EPISODES_PREFIX = "episodes:";

function dayLabel(date: string, today: string): string {
  if (date === today) return "Today";
  if (date === addDays(today, -1)) return "Yesterday";
  return new Date(date + "T12:00:00").toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function DayStepper({
  date,
  today,
  onChange,
}: {
  date: string;
  today: string;
  onChange: (date: string) => void;
}) {
  return (
    <span className="flex items-center gap-2">
      <Button
        variant="text"
        aria-label="Earlier day"
        onClick={() => onChange(addDays(date, -1))}
      >
        ‹ Earlier
      </Button>
      <Button
        variant="text"
        aria-label="Later day"
        disabled={date >= today}
        onClick={() => onChange(addDays(date, 1))}
      >
        Later ›
      </Button>
    </span>
  );
}

function MealsDay({ today }: { today: string }) {
  const [date, setDate] = useState(today);
  const { data, isLoading } = useMealsByDate(date);
  if (isLoading)
    return (
      <div>
        <DayStepper date={date} today={today} onChange={setDate} />
        <LoadingText />
      </div>
    );
  return (
    <DayMealsList
      meals={data?.meals ?? []}
      selectedDate={date}
      today={today}
      headerControl={
        <DayStepper date={date} today={today} onChange={setDate} />
      }
    />
  );
}

function WorkoutsDay({ today }: { today: string }) {
  const [date, setDate] = useState(today);
  const { data } = useFitnessDashboard(date);
  return (
    <DayWorkoutsList
      workouts={data?.workouts ?? []}
      heading={
        date === today
          ? "Today's workouts"
          : `Workouts · ${dayLabel(date, today)}`
      }
      headerControl={
        <DayStepper date={date} today={today} onChange={setDate} />
      }
    />
  );
}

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
}: HealthCardProps) {
  const [panel, setPanel] = useState<DayPanel | null>(null);
  const [episodesOpen, setEpisodesOpen] = useState(false);
  const [chartOpen, setChartOpen] = useState(false);
  const today = todayLocalIso();

  const openLink = (link: HealthFooterLink) => {
    if (link === "day_meals" || link === "day_workouts") {
      setPanel((p) => (p === link ? null : link));
    } else if (link.startsWith(EPISODES_PREFIX)) {
      setEpisodesOpen((open) => !open);
    } else {
      onFooterLink?.(link);
    }
  };

  const dayLink = card.footer.find(
    (f) => f.link === "day_meals" || f.link === "day_workouts",
  )?.link;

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
      {card.footer.length > 0 || dayLink ? (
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
          {dayLink ? (
            <span className="inline-flex gap-1">
              {card.footer.length > 0 ? <span aria-hidden> · </span> : null}
              <Button
                variant="text"
                aria-expanded={panel === dayLink}
                onClick={() => openLink(dayLink)}
              >
                Day ▾
              </Button>
            </span>
          ) : null}
        </div>
      ) : null}
      {card.goal ? <GoalFooter goal={card.goal} /> : null}
      {panel === "day_meals" ? <MealsDay today={today} /> : null}
      {panel === "day_workouts" ? <WorkoutsDay today={today} /> : null}
      {episodesOpen && episodesIssueId ? (
        <ConditionEpisodes issueId={episodesIssueId} />
      ) : null}
      {chartOpen && card.chart ? (
        <HealthChartDialog card={card} onClose={() => setChartOpen(false)} />
      ) : null}
    </Card>
  );
}
