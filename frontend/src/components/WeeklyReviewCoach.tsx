import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { keepWeeklyLesson } from "../api/coaching";
import { queryKeys } from "../lib/queryKeys";
import type { LessonOffer, WeeklyReviewDraft } from "../types/coaching";
import {
  useStartWeeklyReview,
  useWeeklyReview,
  useWeeklyReviewAnswer,
} from "../hooks/useCoaching";
import {
  Button,
  Card,
  Divider,
  Field,
  Heading,
  Input,
  SectionLabel,
  Text,
  Textarea,
} from "../ui";

const STEP_TITLES = [
  "",
  "What happened",
  "One pattern",
  "One change",
  "Next week's behaviour",
];

/**
 * The weekly review (#188): four steps — numbers, one pattern with its sample
 * size, one change, and next week's behaviour with its if–then. The server owns
 * the draft and the step; this surface answers one step at a time and can be
 * left and resumed.
 *
 * The card is offered at the weekly moment (the weekly reflection on screen),
 * the only place a review may be started. A review the user actually started
 * keeps its card on later days so it can be resumed; an untouched draft (step 1)
 * and a finished one (step 5) are hidden away from the moment, so the journal
 * does not carry the card as permanent noise.
 *
 * There is no milestone rung and no fifth WOOP turn.
 *
 * When the review closes a week whose change held, the server attaches a
 * `lesson_offer` (#557): "Keep it as a lesson" saves it as a Memory lesson under
 * Planning with the evidence as its quote, through the ordinary memory create.
 */
export function WeeklyReviewCoach({
  weeklyMoment = false,
}: {
  weeklyMoment?: boolean;
}) {
  const { data: draft } = useWeeklyReview();
  const start = useStartWeeklyReview();
  const answer = useWeeklyReviewAnswer();

  if (!draft) {
    if (!weeklyMoment) return null;
    return (
      <Card as="section" padding="lg">
        <SectionLabel>Weekly review</SectionLabel>
        <Heading variant="section" className="mt-1">
          Review the week
        </Heading>
        <Text as="p" variant="muted" className="mt-1">
          Four steps: what happened, one pattern, one change, next week's
          behaviour. About ten minutes.
        </Text>
        <Button
          className="mt-3"
          variant="gold"
          loading={start.isPending}
          onClick={() => start.mutate(undefined)}
        >
          Start the review
        </Button>
      </Card>
    );
  }

  // Off the weekly surface the card is only a resume affordance: step 1 is an
  // untouched draft and step 5 is already finished, so neither has anything to
  // resume. The server never creates a draft on a plain read, so an untouched
  // one can only come from an explicit start that was then left.
  const canResume = draft.step > 1 && draft.step < 5;
  if (!weeklyMoment && !canResume) return null;

  return (
    <Card as="section" padding="lg" aria-labelledby="coach-review-heading">
      <SectionLabel>Weekly review</SectionLabel>
      <Heading id="coach-review-heading" variant="section" className="mt-1">
        {draft.step >= 5 ? "The week is set" : STEP_TITLES[draft.step]}
      </Heading>
      <Text as="p" variant="muted" className="mt-1">
        {draft.week_start} to {draft.week_end}
      </Text>
      <Divider className="my-3" />
      {draft.lesson_offer ? (
        <LessonOfferBlock
          offer={draft.lesson_offer}
          weekStart={draft.week_start}
        />
      ) : null}
      {draft.step === 1 ? (
        <StepNumbers
          draft={draft}
          onAnswer={answer.mutate}
          pending={answer.isPending}
        />
      ) : null}
      {draft.step === 2 ? (
        <StepPattern
          draft={draft}
          onAnswer={answer.mutate}
          pending={answer.isPending}
        />
      ) : null}
      {draft.step === 3 ? (
        <StepChange
          // A suggestion that arrives later (a pattern carried in from the Focus
          // page) re-seeds the box.
          key={`${draft.id}:${draft.suggested_change ?? ""}`}
          draft={draft}
          onAnswer={answer.mutate}
          pending={answer.isPending}
        />
      ) : null}
      {draft.step === 4 ? (
        <StepBehaviour
          draft={draft}
          onAnswer={answer.mutate}
          pending={answer.isPending}
        />
      ) : null}
      {draft.step >= 5 ? <StepDone draft={draft} /> : null}
    </Card>
  );
}

type AnswerFn = ReturnType<typeof useWeeklyReviewAnswer>["mutate"];

function LessonOfferBlock({
  offer,
  weekStart,
}: {
  offer: LessonOffer;
  weekStart: string;
}) {
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () => keepWeeklyLesson(weekStart),
    onSuccess: () =>
      Promise.all(
        [
          queryKeys.coaching.weeklyReview(),
          queryKeys.memories(),
          queryKeys.mental.all(),
        ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
      ),
  });

  return (
    <div className="mb-3 space-y-1" aria-label="Last week's change held">
      <Text as="p" variant="body-strong">
        Last week's change held
      </Text>
      <Text as="p" variant="muted">
        {offer.quote}
      </Text>
      {save.isSuccess ? (
        <Text as="p" variant="dim">
          Saved as a lesson under Planning.
        </Text>
      ) : (
        <>
          <Text as="p" variant="body">
            {offer.text}
          </Text>
          <Button
            variant="gold-outline"
            loading={save.isPending}
            onClick={() => save.mutate()}
          >
            Keep it as a lesson
          </Button>
          {save.isError ? (
            <Text as="p" variant="dim">
              Could not save the lesson. Try again.
            </Text>
          ) : null}
        </>
      )}
    </div>
  );
}

function StepNumbers({
  draft,
  onAnswer,
  pending,
}: {
  draft: WeeklyReviewDraft;
  onAnswer: AnswerFn;
  pending: boolean;
}) {
  const numbers = draft.numbers;
  if (!numbers) return null;
  const rows: Array<[string, number]> = [
    ["Planned", numbers.planned],
    ["Done", numbers.done],
    ["Dropped", numbers.dropped],
    ["Still open", numbers.open],
  ];
  return (
    <div>
      <div className="space-y-1">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between">
            <Text as="span" variant="body">
              {label}
            </Text>
            <Text as="span" variant="muted">
              {value}
            </Text>
          </div>
        ))}
      </div>
      <Text as="p" variant="dim" className="mt-2">
        These are counts, not a score.
      </Text>
      <Button
        className="mt-3"
        variant="gold"
        loading={pending}
        onClick={() =>
          onAnswer({ weekStart: draft.week_start, step: 1, answer: {} })
        }
      >
        Continue
      </Button>
    </div>
  );
}

function StepPattern({
  draft,
  onAnswer,
  pending,
}: {
  draft: WeeklyReviewDraft;
  onAnswer: AnswerFn;
  pending: boolean;
}) {
  const pattern = draft.pattern;
  if (!pattern) return null;
  return (
    <div>
      <Text as="p" variant="prose">
        {pattern.statement}
      </Text>
      <Text as="p" variant="micro" className="mt-2">
        {pattern.sample_size} occurrence{pattern.sample_size === 1 ? "" : "s"}
      </Text>
      <Button
        className="mt-3"
        variant="gold"
        loading={pending}
        onClick={() =>
          onAnswer({ weekStart: draft.week_start, step: 2, answer: {} })
        }
      >
        Continue
      </Button>
    </div>
  );
}

function StepChange({
  draft,
  onAnswer,
  pending,
}: {
  draft: WeeklyReviewDraft;
  onAnswer: AnswerFn;
  pending: boolean;
}) {
  // A focus pattern's proposed change is a suggestion: it pre-fills the box only.
  const [change, setChange] = useState(
    draft.change ?? draft.suggested_change ?? "",
  );
  return (
    <div>
      <Text as="p" variant="body">
        What is the one thing you want to change next week?
      </Text>
      <Textarea
        className="mt-2"
        rows={3}
        value={change}
        onChange={(event) => setChange(event.target.value)}
      />
      <Button
        className="mt-3"
        variant="gold"
        disabled={change.trim().length === 0}
        loading={pending}
        onClick={() =>
          onAnswer({
            weekStart: draft.week_start,
            step: 3,
            answer: { change: change.trim() },
          })
        }
      >
        Continue
      </Button>
    </div>
  );
}

function StepBehaviour({
  draft,
  onAnswer,
  pending,
}: {
  draft: WeeklyReviewDraft;
  onAnswer: AnswerFn;
  pending: boolean;
}) {
  const [text, setText] = useState(draft.behaviour?.text ?? "");
  const [anchor, setAnchor] = useState(draft.behaviour?.anchor ?? "");
  const [minimum, setMinimum] = useState(
    draft.behaviour?.bad_day_minimum ?? "",
  );
  const [ifThen, setIfThen] = useState(draft.behaviour?.if_then ?? "");
  const complete =
    text.trim() && anchor.trim() && minimum.trim() && ifThen.trim();

  return (
    <div className="space-y-3">
      <Field label="The behaviour" htmlFor="review-behaviour">
        <Input
          id="review-behaviour"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Run twice this week"
        />
      </Field>
      <Field label="Anchor — when and where" htmlFor="review-anchor">
        <Input
          id="review-anchor"
          value={anchor}
          onChange={(event) => setAnchor(event.target.value)}
          placeholder="After I pour my morning coffee"
        />
      </Field>
      <Field label="Bad-day minimum" htmlFor="review-minimum">
        <Input
          id="review-minimum"
          value={minimum}
          onChange={(event) => setMinimum(event.target.value)}
          placeholder="Ten minutes counts"
        />
      </Field>
      <Field label="If–then" htmlFor="review-if-then">
        <Input
          id="review-if-then"
          value={ifThen}
          onChange={(event) => setIfThen(event.target.value)}
          placeholder="If it rains, I use the treadmill"
        />
      </Field>
      <Button
        variant="gold"
        disabled={!complete}
        loading={pending}
        onClick={() =>
          onAnswer({
            weekStart: draft.week_start,
            step: 4,
            answer: {
              text: text.trim(),
              anchor: anchor.trim(),
              bad_day_minimum: minimum.trim(),
              if_then: ifThen.trim(),
            },
          })
        }
      >
        Set the week
      </Button>
    </div>
  );
}

function StepDone({ draft }: { draft: WeeklyReviewDraft }) {
  return (
    <div className="space-y-2">
      {draft.behaviour ? (
        <div>
          <Text as="p" variant="body-strong">
            {draft.behaviour.text}
          </Text>
          <Text as="p" variant="muted">
            {draft.behaviour.anchor}
          </Text>
          <Text as="p" variant="muted">
            If {draft.behaviour.if_then}
          </Text>
          <Text as="p" variant="dim">
            On a bad day: {draft.behaviour.bad_day_minimum}
          </Text>
        </div>
      ) : null}
      <Text as="p" variant="dim">
        The coach will ask about this next week.
      </Text>
    </div>
  );
}
