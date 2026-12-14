import { useCallback, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { DayCard } from "../components/health/DayCard";
import { HealthCard } from "../components/health/HealthCard";
import { WeekStrip } from "../components/health/WeekStrip";
import {
  DayOneCard,
  HiddenLine,
  NeedsAttention,
  ResolvedLine,
} from "../components/health/HealthPageSections";
import { HealthProfileSelector } from "../components/HealthProfileSelector";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import {
  conditionIdOf,
  useConditionActions,
  useHealthPage,
  usePlaceHealthCard,
} from "../hooks/useHealthPage";
import { useHealthDay } from "../hooks/useHealthDay";
import { isValidIsoDate } from "../lib/dates";
import { useSurface } from "../hooks/useSurface";
import { AddedView } from "../components/home/AddedView";
import { Banner, Heading, LoadingText, Text } from "../ui";
import type { HealthFooterLink } from "../types/healthPage";

/** DOM id a Needs-attention row scrolls to. */
const healthCardAnchor = (key: string) => `health-card-${key}`;

/**
 * Health (#555): one calm column. The page reads; Jarvis writes — there is no
 * text box, Capture button or form here. Everything on it comes from
 * `useHealthPage`, so a Conversation turn that logs a first entry of a new
 * kind makes its card appear through the `fitness` / `sleep` Effect, with no
 * reload.
 */
export function Health() {
  const { profile, profileUserId, role } = useHealthProfile();
  const navigate = useNavigate();
  const { data: page, isLoading, isError } = useHealthPage();
  const [searchParams, setSearchParams] = useSearchParams();
  const dayParam = searchParams.get("day");
  const pickedParam =
    dayParam && isValidIsoDate(dayParam) ? dayParam : undefined;
  const {
    data: day,
    isPlaceholderData,
    error: dayError,
  } = useHealthDay(pickedParam);
  // A day the server refuses (422: in the future) falls back to today instead
  // of leaving the page without its strip and Day card.
  const dayRefused =
    (dayError as { response?: { status?: number } } | null)?.response
      ?.status === 422;
  useEffect(() => {
    if (dayRefused && dayParam !== null) {
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.delete("day");
          return next;
        },
        { replace: true },
      );
    }
  }, [dayRefused, dayParam, setSearchParams]);
  // Missing means today; the server says which day that is. While the next day
  // loads, the address already names it, so the strip and charts follow at once.
  const picked =
    (isPlaceholderData ? (pickedParam ?? day?.today) : day?.date) ??
    pickedParam;
  const pickDay = useCallback(
    (date: string) => {
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (day && date === day.today) next.delete("day");
          else next.set("day", date);
          return next;
        },
        { replace: false },
      );
    },
    [day, setSearchParams],
  );
  const place = usePlaceHealthCard();
  const conditions = useConditionActions();
  const surface = useSurface("health");
  const shared = role !== "owner";
  const profileQuery =
    shared && profileUserId
      ? `&profile=${encodeURIComponent(profileUserId)}`
      : "";

  const openCard = useCallback((key: string) => {
    document
      .getElementById(healthCardAnchor(key))
      ?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, []);

  const onFooterLink = useCallback(
    (link: HealthFooterLink) => {
      if (link.startsWith("visit_brief:")) {
        const id = link.slice("visit_brief:".length);
        navigate(
          `/health/visit-brief?brief=${encodeURIComponent(id)}${profileQuery}`,
        );
      } else if (link.startsWith("goal:")) {
        navigate(`/goals?goal=${encodeURIComponent(link.slice(5))}`);
      }
    },
    [navigate, profileQuery],
  );

  return (
    <div className="mx-auto w-full min-w-0 max-w-[720px] space-y-4 px-4 py-6 md:px-6 md:py-8">
      <header className="flex items-center justify-between gap-3">
        <Heading as="h1" variant="display" className="min-w-0 truncate">
          {profile && shared ? `${profile.name}’s health` : "Health"}
        </Heading>
        <HealthProfileSelector />
      </header>

      {isLoading ? (
        <LoadingText>Loading…</LoadingText>
      ) : isError || !page ? (
        <Banner tone="danger">
          Couldn’t load your health page. Please try again.
        </Banner>
      ) : page.day_one ? (
        <DayOneCard isOwner={page.is_owner} />
      ) : (
        <>
          <NeedsAttention
            rows={page.needs_attention}
            profileQuery={profileQuery}
            onOpenCard={openCard}
          />
          {day ? (
            <>
              <WeekStrip
                week={day.week}
                picked={picked ?? day.date}
                today={day.today}
                onPick={pickDay}
              />
              <DayCard day={day} />
            </>
          ) : null}
          {page.cards.length === 0 ? (
            <Text variant="label" tone="muted">
              No cards to show. Tell Jarvis what you ate, how you slept, or
              what’s bothering you.
            </Text>
          ) : null}
          {page.cards.length > 0 ? (
            <Heading as="h2" variant="rail">
              Trends
            </Heading>
          ) : null}
          {page.cards.map((card) => (
            <div
              key={card.key}
              id={healthCardAnchor(card.key)}
              className="min-w-0 scroll-mt-4"
            >
              <HealthCard
                card={card}
                day={picked}
                onArchive={() =>
                  place.mutate({ key: card.key, placement: { hidden: true } })
                }
                onDone={
                  conditionIdOf(card.key)
                    ? () =>
                        void conditions.done(conditionIdOf(card.key) as string)
                    : undefined
                }
                onDelete={
                  conditionIdOf(card.key)
                    ? () => void conditions.remove(card)
                    : undefined
                }
                onFooterLink={onFooterLink}
              />
            </div>
          ))}
          {!shared
            ? surface.screens
                .flat()
                .map((entry) => (
                  <AddedView
                    key={entry.view_id}
                    entry={entry}
                    surfaceLabel="Health"
                    onRemove={(title) =>
                      void surface.remove(entry.view_id, title)
                    }
                  />
                ))
            : null}
          <HiddenLine
            hidden={page.hidden}
            onShow={(key) =>
              place.mutate({ key, placement: { hidden: false } })
            }
          />
          <ResolvedLine
            resolved={page.resolved}
            onReopen={shared ? undefined : (id) => void conditions.reopen(id)}
          />
        </>
      )}
    </div>
  );
}
