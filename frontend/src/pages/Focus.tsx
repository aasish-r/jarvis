import { useCallback } from "react";
import { isAxiosError } from "axios";
import { useSearchParams } from "react-router-dom";
import { useRevealConversation } from "../components/conversationReveal";
import { useConversationSpine } from "../components/useConversationSpine";
import { ChangeCard } from "../components/focus/ChangeCard";
import { DayView } from "../components/focus/DayView";
import { FiguresRow } from "../components/focus/FiguresRow";
import { LessonsCard } from "../components/focus/LessonsCard";
import { NextToTry } from "../components/focus/NextToTry";
import { TargetStrip } from "../components/focus/TargetStrip";
import { TrendCharts } from "../components/focus/TrendCharts";
import { WhereTimeWent } from "../components/focus/WhereTimeWent";
import { WhyCard } from "../components/focus/WhyCard";
import { dayMonth } from "../components/focus/format";
import {
  useAcceptFocusNext,
  useAcceptFocusTarget,
  useFocusChange,
  useFocusDay,
  useFocusNext,
  useFocusWeek,
  useMarkAsWork,
} from "../hooks/useFocusWeek";
import { addDays, isValidIsoDate, mondayOf, todayLocalIso } from "../lib/dates";
import type { FocusNextAccept } from "../types/coaching";
import type { FocusPeriod, FocusTheme, FocusView } from "../types/mental";
import {
  Banner,
  Button,
  Heading,
  IconButton,
  LoadingText,
  useToast,
} from "../ui";

function monthStart(iso: string): string {
  return `${iso.slice(0, 7)}-01`;
}

function shiftMonth(iso: string, by: number): string {
  const date = new Date(`${monthStart(iso)}T12:00:00`);
  date.setMonth(date.getMonth() + by);
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  return `${y}-${m}-01`;
}

function periodStart(iso: string, period: FocusView): string {
  if (period === "day") return iso;
  return period === "week" ? mondayOf(iso) : monthStart(iso);
}

const VIEWS: { view: FocusView; label: string }[] = [
  { view: "day", label: "Day" },
  { view: "week", label: "Week" },
  { view: "month", label: "Month" },
];

/** The day to land on when the view changes: today if the new view holds it. */
function carryStart(
  start: string,
  from: FocusView,
  to: FocusView,
  today: string,
): string {
  if (to === "day") {
    const first = periodStart(start, from);
    const last =
      from === "week"
        ? addDays(first, 6)
        : from === "month"
          ? addDays(shiftMonth(first, 1), -1)
          : first;
    if (today >= first && today <= last) return today;
    return first > today ? today : first;
  }
  return periodStart(start, to);
}

function periodLabel(start: string, end: string, period: FocusView) {
  if (period === "day") {
    return new Date(`${start}T12:00:00`).toLocaleDateString(undefined, {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
  }
  if (period === "month") {
    return new Date(`${start}T12:00:00`).toLocaleDateString(undefined, {
      month: "long",
      year: "numeric",
    });
  }
  return `${dayMonth(start)} – ${dayMonth(end)}`;
}

export function Focus() {
  const today = todayLocalIso();
  const [params, setParams] = useSearchParams();
  const rawPeriod = params.get("period");
  const period: FocusView =
    rawPeriod === "week" || rawPeriod === "month" ? rawPeriod : "day";
  const rawStart = params.get("start");
  const requested = rawStart && isValidIsoDate(rawStart) ? rawStart : today;
  // The Day view cannot pass today.
  const start = periodStart(
    period === "day" && requested > today ? today : requested,
    period,
  );

  const toast = useToast();
  const { send } = useConversationSpine();
  const reveal = useRevealConversation();
  const isDay = period === "day";
  const weekQuery = useFocusWeek(start, isDay ? "week" : period, !isDay);
  const dayQuery = useFocusDay(start, isDay);
  const change = useFocusChange();
  const next = useFocusNext();
  const acceptNext = useAcceptFocusNext();
  const acceptTarget = useAcceptFocusTarget();
  const markAsWork = useMarkAsWork();

  const go = useCallback(
    (nextStart: string, nextPeriod: FocusView) => {
      setParams({ period: nextPeriod, start: nextStart }, { replace: false });
    },
    [setParams],
  );
  const step = (dir: 1 | -1) =>
    go(
      period === "day"
        ? addDays(start, dir)
        : period === "week"
          ? addDays(start, 7 * dir)
          : shiftMonth(start, dir),
      period,
    );

  const askJarvis = (message: string) => {
    reveal();
    void send(message);
  };

  const makeChange = async (body: FocusNextAccept) => {
    try {
      const res = await acceptNext.mutateAsync(body);
      reveal();
      // Name the review it landed in, so the Weekly review that opens shows it.
      void send(
        `I want to make this next week's change: ${res.pattern.proposed_change} Walk me through it in my Weekly review for the week starting ${res.week_start}.`,
      );
    } catch (error) {
      toast({
        tone: "danger",
        message:
          isAxiosError(error) && error.response?.status === 501
            ? "Jarvis can't carry this into the Weekly review yet."
            : "Couldn't carry that into your Weekly review.",
      });
    }
  };

  const themeAsk = (theme: FocusTheme) =>
    askJarvis(
      `People pull me away in focus with: "${theme.label}" (${theme.count} times, e.g. "${theme.example_quote}"). What should I try?`,
    );

  const week = isDay ? undefined : weekQuery.data;
  const active = isDay ? dayQuery : weekQuery;
  const nextToTry = (
    <NextToTry
      data={next.data}
      busy={acceptNext.isPending}
      onMakeChange={(id) => void makeChange({ pattern_id: id })}
      onAskJarvis={(statement) =>
        askJarvis(`About my focus: ${statement} What should I try?`)
      }
    />
  );

  const changeStart = change.data?.started_on ?? null;

  return (
    <div className="max-w-4xl space-y-4 px-6 py-8" data-testid="focus-page">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle pb-3">
        <Heading as="h1" variant="display">
          Focus
        </Heading>
        <div className="flex items-center gap-3">
          <div className="flex gap-1" role="group" aria-label="View">
            {VIEWS.map(({ view, label }) => (
              <Button
                key={view}
                size="sm"
                variant={view === period ? "gold-outline" : "ghost"}
                aria-pressed={view === period}
                onClick={() => go(carryStart(start, period, view, today), view)}
              >
                {label}
              </Button>
            ))}
          </div>
          <div className="flex items-center gap-1">
            <IconButton
              label={`Previous ${period}`}
              size="md"
              onClick={() => step(-1)}
            >
              ‹
            </IconButton>
            <span className="min-w-28 text-center text-body-sm tabular-nums text-text-secondary">
              {isDay
                ? periodLabel(start, start, period)
                : week
                  ? periodLabel(week.start, week.end, period)
                  : periodLabel(start, start, period)}
            </span>
            <IconButton
              label={`Next ${period}`}
              size="md"
              disabled={addDays(start, 0) >= periodStart(today, period)}
              onClick={() => step(1)}
            >
              ›
            </IconButton>
          </div>
        </div>
      </header>

      {active.isLoading && <LoadingText>Loading focus…</LoadingText>}
      {active.isError && (
        <Banner tone="danger">
          Couldn&apos;t load your focus.{" "}
          <Button variant="text" onClick={() => void active.refetch()}>
            Retry
          </Button>
        </Banner>
      )}

      {isDay && dayQuery.data && (
        <>
          <DayView day={dayQuery.data} />
          {nextToTry}
        </>
      )}

      {week && (
        <>
          <ChangeCard data={change.data} />
          <FiguresRow figures={week.figures} period={period as FocusPeriod} />
          <TrendCharts week={week} changeStart={changeStart} />
          <WhereTimeWent week={week} />
          <WhyCard
            why={week.why}
            onMakeChange={(t) =>
              void makeChange({
                theme: t.label,
                start,
                period: period as FocusPeriod,
              })
            }
            onAskJarvis={themeAsk}
            onMarkAsWork={(id) =>
              markAsWork.mutate(id, {
                onError: () =>
                  toast({
                    tone: "danger",
                    message: "Couldn't mark that as work.",
                  }),
              })
            }
          />
          {nextToTry}
          <TargetStrip
            target={week.target}
            busy={acceptTarget.isPending}
            onAccept={() => {
              const offer = week.target.offer;
              if (!offer) return;
              acceptTarget.mutate(
                { direction: offer.direction, to_minutes: offer.to_minutes },
                {
                  onError: (error) => {
                    if (
                      !(isAxiosError(error) && error.response?.status === 409)
                    )
                      toast({
                        tone: "danger",
                        message: "Couldn't change the target.",
                      });
                  },
                },
              );
            }}
          />
          <LessonsCard lessons={week.lessons} />
        </>
      )}
    </div>
  );
}
