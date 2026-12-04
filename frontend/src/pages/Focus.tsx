import { useCallback } from "react";
import { isAxiosError } from "axios";
import { useSearchParams } from "react-router-dom";
import { useRevealConversation } from "../components/conversationReveal";
import { useConversationSpine } from "../components/useConversationSpine";
import { BestHours } from "../components/focus/BestHours";
import { ChangeCard } from "../components/focus/ChangeCard";
import { FiguresRow } from "../components/focus/FiguresRow";
import { LessonsCard } from "../components/focus/LessonsCard";
import { NextToTry } from "../components/focus/NextToTry";
import { TargetStrip } from "../components/focus/TargetStrip";
import { TodayCard } from "../components/focus/TodayCard";
import { TrendCharts } from "../components/focus/TrendCharts";
import { WhereTimeWent } from "../components/focus/WhereTimeWent";
import { WhyCard } from "../components/focus/WhyCard";
import { dayMonth } from "../components/focus/format";
import {
  useAcceptFocusNext,
  useAcceptFocusTarget,
  useFocusChange,
  useFocusNext,
  useFocusWeek,
  useMarkAsWork,
} from "../hooks/useFocusWeek";
import { addDays, isValidIsoDate, mondayOf, todayLocalIso } from "../lib/dates";
import type { FocusNextAccept } from "../types/coaching";
import type { FocusPeriod, FocusTheme } from "../types/mental";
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

function periodStart(iso: string, period: FocusPeriod): string {
  return period === "week" ? mondayOf(iso) : monthStart(iso);
}

function periodLabel(start: string, end: string, period: FocusPeriod) {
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
  const period: FocusPeriod =
    params.get("period") === "month" ? "month" : "week";
  const rawStart = params.get("start");
  const start = periodStart(
    rawStart && isValidIsoDate(rawStart) ? rawStart : today,
    period,
  );

  const toast = useToast();
  const { send } = useConversationSpine();
  const reveal = useRevealConversation();
  const weekQuery = useFocusWeek(start, period);
  const change = useFocusChange();
  const next = useFocusNext();
  const acceptNext = useAcceptFocusNext();
  const acceptTarget = useAcceptFocusTarget();
  const markAsWork = useMarkAsWork();

  const go = useCallback(
    (nextStart: string, nextPeriod: FocusPeriod) => {
      setParams({ period: nextPeriod, start: nextStart }, { replace: false });
    },
    [setParams],
  );
  const step = (dir: 1 | -1) =>
    go(
      period === "week" ? addDays(start, 7 * dir) : shiftMonth(start, dir),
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

  const week = weekQuery.data;
  const changeStart = change.data?.started_on ?? null;

  return (
    <div className="max-w-4xl space-y-4 px-6 py-8" data-testid="focus-page">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle pb-3">
        <Heading as="h1" variant="hero">
          Focus
        </Heading>
        <div className="flex items-center gap-3">
          <div className="flex gap-1" role="group" aria-label="Period">
            {(["week", "month"] as const).map((p) => (
              <Button
                key={p}
                size="sm"
                variant={p === period ? "gold-outline" : "ghost"}
                aria-pressed={p === period}
                onClick={() => go(periodStart(start, p), p)}
              >
                {p === "week" ? "Week" : "Month"}
              </Button>
            ))}
          </div>
          <div className="flex items-center gap-1">
            <IconButton
              label={period === "week" ? "Previous week" : "Previous month"}
              size="md"
              onClick={() => step(-1)}
            >
              ‹
            </IconButton>
            <span className="min-w-28 text-center text-body-sm tabular-nums text-text-secondary">
              {week
                ? periodLabel(week.start, week.end, period)
                : periodLabel(start, start, period)}
            </span>
            <IconButton
              label={period === "week" ? "Next week" : "Next month"}
              size="md"
              disabled={addDays(start, 0) >= periodStart(today, period)}
              onClick={() => step(1)}
            >
              ›
            </IconButton>
          </div>
        </div>
      </header>

      {weekQuery.isLoading && <LoadingText>Loading focus…</LoadingText>}
      {weekQuery.isError && (
        <Banner tone="danger">
          Couldn&apos;t load your focus.{" "}
          <Button variant="text" onClick={() => void weekQuery.refetch()}>
            Retry
          </Button>
        </Banner>
      )}

      {week && (
        <>
          <ChangeCard data={change.data} />
          <FiguresRow figures={week.figures} period={period} />
          <TrendCharts week={week} changeStart={changeStart} />
          <WhereTimeWent week={week} />
          <WhyCard
            why={week.why}
            onMakeChange={(t) =>
              void makeChange({ theme: t.label, start, period })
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
          <NextToTry
            data={next.data}
            busy={acceptNext.isPending}
            onMakeChange={(id) => void makeChange({ pattern_id: id })}
            onAskJarvis={(statement) =>
              askJarvis(`About my focus: ${statement} What should I try?`)
            }
          />
          {period === "week" && <BestHours data={week.best_hours} />}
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
          {week.today >= week.start && week.today <= week.end && (
            <TodayCard today={week.today_detail} />
          )}
          <LessonsCard lessons={week.lessons} />
        </>
      )}
    </div>
  );
}
