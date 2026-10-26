import { useState } from "react";
import type {
  BoardLearningCard,
  BoardObservation,
  BoardSuggestion,
  BoardSuggestionSection,
} from "../api/coaching";
import { Button, SectionLabel, Text, cn } from "../ui";
import { suggestionAccept } from "../lib/boardSuggestion";

export interface CoachMarginProps {
  /** `mobile` renders a slim strip with the rest behind a disclosure. */
  layout?: "desktop" | "mobile";
  observation: BoardObservation | null;
  /** The coach's one line. The margin is its only surface (round 2). */
  ambientLine: string | null;
  suggestions: BoardSuggestion[];
  learningCard: BoardLearningCard | null;
  more: boolean;
  /** The suggestion whose capture is in flight, if any. */
  busySuggestionId?: string | null;
  onDismiss(): void;
  onAcceptSuggestion(suggestion: BoardSuggestion): void;
  onDiscussSuggestion(suggestion: BoardSuggestion): void;
  /** Opens the task named by the suggestion in the board's task detail modal. */
  onOpenSuggestionTask?(suggestion: BoardSuggestion): void;
  /** Opens the learning's evidence; the card itself is the affordance. */
  onOpenLearning?(card: BoardLearningCard): void;
}

/** A paper "tape" strip: the mockup's mark for a found/generated note. */
function Tape({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "absolute -top-1.5 h-2 w-9 -rotate-2 rounded-sm border border-accent-gold/30 bg-accent-gold-pale",
        className,
      )}
    />
  );
}

function ObservationNote({
  observation,
  more,
  onDismiss,
  showWhy,
}: {
  observation: BoardObservation;
  more: boolean;
  onDismiss(): void;
  showWhy: boolean;
}) {
  const [whyOpen, setWhyOpen] = useState(false);
  return (
    <div
      data-testid="coach-observation"
      className="relative flex flex-col gap-1.5 rounded-sm border border-border-default bg-note-cream p-3 shadow-sm"
    >
      <Tape className="left-4" />
      <Text as="p" variant="body-strong">
        {observation.statement}
      </Text>
      <Text as="p" variant="quote">
        {observation.question}
      </Text>
      <Text variant="micro" data-testid="coach-observation-meta">
        {observation.sample_size} × {observation.provenance}
      </Text>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {showWhy ? (
          <Button
            variant="text"
            size="sm"
            aria-expanded={whyOpen}
            onClick={() => setWhyOpen((open) => !open)}
          >
            Why this?
          </Button>
        ) : null}
        <Button variant="text" size="sm" onClick={onDismiss}>
          Dismiss observation
        </Button>
        {more ? <Text variant="micro">1 more observation</Text> : null}
      </div>
      {showWhy && whyOpen ? (
        <Text variant="dim" data-testid="coach-why">
          Grounded in your own board: {observation.provenance}. The number is
          the real trigger ({observation.sample_size}), not an estimate.
        </Text>
      ) : null}
    </div>
  );
}

/** The coach line lives only here; a line can simply be ignored (round 2). */
function AmbientNote({ line }: { line: string }) {
  return (
    <div
      data-testid="coach-ambient"
      className="relative rounded-sm border border-dashed border-accent-gold-soft bg-accent-gold-pale/40 p-3 shadow-sm"
    >
      <Tape className="right-5 rotate-2" />
      <Text as="p" variant="quote">
        {line}
      </Text>
    </div>
  );
}

/** The margin's fixed order: actions first, the discussion group last. */
const SUGGESTION_SECTIONS: { id: BoardSuggestionSection; label: string }[] = [
  { id: "today", label: "Add to today" },
  { id: "this_week", label: "Add to this week" },
  { id: "worth_a_look", label: "Worth a look" },
];

function SuggestionCard({
  suggestion,
  busySuggestionId,
  onAcceptSuggestion,
  onDiscussSuggestion,
  onOpenSuggestionTask,
}: {
  suggestion: BoardSuggestion;
  busySuggestionId?: string | null;
  onAcceptSuggestion(suggestion: BoardSuggestion): void;
  onDiscussSuggestion(suggestion: BoardSuggestion): void;
  onOpenSuggestionTask?(suggestion: BoardSuggestion): void;
}) {
  const accept = suggestionAccept(suggestion);
  const taskTitle = suggestion.task_title;
  // The title and reason are the way to the task itself; the action row below
  // stays its own gestures, so the region and the buttons never overlap.
  const body = (
    <>
      <Text
        variant="body-strong"
        className={cn(onOpenSuggestionTask && "hover:underline")}
      >
        {suggestion.title}
      </Text>
      <Text variant="dim">{suggestion.reason}</Text>
    </>
  );
  return (
    <div
      data-testid="coach-suggestion"
      className="flex flex-col gap-1.5 rounded-sm border border-border-subtle bg-bg-card p-2.5 shadow-sm"
    >
      {onOpenSuggestionTask ? (
        <div
          role="button"
          tabIndex={0}
          aria-label={`Open task: ${taskTitle}`}
          className="flex cursor-pointer flex-col gap-1.5 rounded-sm"
          onClick={() => onOpenSuggestionTask(suggestion)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              onOpenSuggestionTask(suggestion);
            }
          }}
        >
          {body}
        </div>
      ) : (
        body
      )}
      <div className="flex items-center gap-1">
        {/* A one-tap accept only where the suggestion names a board
            action; the decision suggestions stay Discuss-only. */}
        {accept ? (
          <Button
            variant="ghost"
            size="sm"
            aria-label={`${accept.label}: ${taskTitle}`}
            disabled={busySuggestionId === suggestion.id}
            onClick={() => onAcceptSuggestion(suggestion)}
          >
            {accept.label}
          </Button>
        ) : null}
        <Button
          variant="text"
          size="sm"
          aria-label={`Discuss ${suggestion.title}`}
          onClick={() => onDiscussSuggestion(suggestion)}
        >
          Discuss
        </Button>
      </div>
    </div>
  );
}

function SuggestionSections({
  suggestions,
  busySuggestionId,
  onAcceptSuggestion,
  onDiscussSuggestion,
  onOpenSuggestionTask,
}: {
  suggestions: BoardSuggestion[];
  busySuggestionId?: string | null;
  onAcceptSuggestion(suggestion: BoardSuggestion): void;
  onDiscussSuggestion(suggestion: BoardSuggestion): void;
  onOpenSuggestionTask?(suggestion: BoardSuggestion): void;
}) {
  // The server owns order and caps; the client only groups by heading and
  // hides a heading with nothing under it.
  const groups = SUGGESTION_SECTIONS.map(({ id, label }) => ({
    id,
    label,
    suggestions: suggestions.filter((suggestion) => suggestion.section === id),
  })).filter((group) => group.suggestions.length > 0);

  return (
    <>
      {groups.map((group, index) => (
        <div
          key={group.id}
          data-testid={`coach-suggestions-${group.id}`}
          className={cn(
            "flex flex-col gap-2",
            index > 0 && "border-t border-border-subtle pt-2.5",
          )}
        >
          <SectionLabel>{group.label}</SectionLabel>
          {group.suggestions.map((suggestion) => (
            <SuggestionCard
              key={suggestion.id}
              suggestion={suggestion}
              busySuggestionId={busySuggestionId}
              onAcceptSuggestion={onAcceptSuggestion}
              onDiscussSuggestion={onDiscussSuggestion}
              onOpenSuggestionTask={onOpenSuggestionTask}
            />
          ))}
        </div>
      ))}
    </>
  );
}

function LearningNote({
  card,
  onOpenLearning,
}: {
  card: BoardLearningCard;
  onOpenLearning?(card: BoardLearningCard): void;
}) {
  // One affordance per action: when the learning can be opened, the whole card
  // is the target (no separate "Open evidence" button beside it).
  return (
    <div
      data-testid="coach-learning"
      className={cn(
        "relative flex flex-col gap-1 rounded-sm border border-border-default bg-note-cream p-3 shadow-sm",
        onOpenLearning && "cursor-pointer hover:border-border-focus",
      )}
      role={onOpenLearning ? "button" : undefined}
      tabIndex={onOpenLearning ? 0 : undefined}
      aria-label={onOpenLearning ? `Open learning: ${card.title}` : undefined}
      onClick={onOpenLearning ? () => onOpenLearning(card) : undefined}
      onKeyDown={
        onOpenLearning
          ? (event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onOpenLearning(card);
              }
            }
          : undefined
      }
    >
      {/* A paper "tape" marks this as a found learning, not a quote slot. */}
      <Tape className="left-5 -rotate-2" />
      <SectionLabel>Learning</SectionLabel>
      <Text
        variant="body-strong"
        className={cn(onOpenLearning && "hover:underline")}
      >
        {card.title}
      </Text>
      <Text as="p" variant="body" className="line-clamp-2">
        {card.lesson}
      </Text>
      <div className="flex flex-wrap items-center gap-2">
        <Text variant="micro">
          {card.evidence_count} reflections · {card.source_date}
        </Text>
      </div>
    </div>
  );
}

/**
 * The coach's quiet margin: at most one grounded observation, one coach line,
 * up to two suggestions per destination section and one taped learning. An
 * actionable suggestion carries a one-tap board gesture on its card; the
 * worth-a-look ones offer Discuss alone.
 * Everything here is server copy over the user's own data; the margin never
 * measures or scolds.
 *
 * Two click targets sit over the copy: a suggestion's title + reason opens that
 * task in the board's detail modal (`onOpenSuggestionTask`), and a learning
 * card opens its evidence (`onOpenLearning`). Both are the repo's role="button"
 * card pattern — Enter/Space activate them, and without the callback the card
 * renders as plain read-only copy. The buttons on a suggestion stay their own
 * gestures and never open the task.
 *
 * Desktop renders it as the board's right-hand column (mockup D's margin): a
 * header line and compact tape/sticky cards, so the board stays primary. The
 * phone keeps the slim strip with a "More from coach" disclosure.
 */
export function CoachMargin({
  layout = "desktop",
  observation,
  ambientLine,
  suggestions,
  learningCard,
  more,
  busySuggestionId,
  onDismiss,
  onAcceptSuggestion,
  onDiscussSuggestion,
  onOpenSuggestionTask,
  onOpenLearning,
}: CoachMarginProps) {
  const [moreOpen, setMoreOpen] = useState(false);
  const hasMore = suggestions.length > 0 || Boolean(learningCard);
  const empty = !observation && !ambientLine && !hasMore;
  if (empty) return null;

  const mobile = layout === "mobile";
  const showMore = !mobile || moreOpen;
  // A sticky observation can outlive the read that composed it, so the margin
  // never repeats the card the note already names as a suggestion below it.
  const subjectTaskId = observation?.subject_task_id ?? null;
  const visibleSuggestions = suggestions.filter(
    (suggestion) => suggestion.task_id !== subjectTaskId,
  );

  return (
    <section
      data-testid="coach-margin"
      data-layout={layout}
      aria-label="Coach"
      className={cn(
        "flex flex-col gap-3",
        mobile && "rounded-md border border-border-subtle bg-bg-page p-2",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <SectionLabel>Coach</SectionLabel>
          {!mobile ? (
            <span className="flex items-center gap-1 text-micro italic text-text-dim">
              <span
                aria-hidden="true"
                className="h-1 w-1 rounded-pill bg-accent-gold-soft"
              />
              reading the board
            </span>
          ) : null}
        </div>
        {hasMore && mobile ? (
          <Button
            variant="text"
            size="sm"
            aria-expanded={moreOpen}
            onClick={() => setMoreOpen((open) => !open)}
          >
            More from coach
          </Button>
        ) : null}
      </div>
      {observation ? (
        <ObservationNote
          observation={observation}
          more={more}
          onDismiss={onDismiss}
          showWhy={!mobile}
        />
      ) : null}
      {ambientLine ? <AmbientNote line={ambientLine} /> : null}
      {showMore && visibleSuggestions.length > 0 ? (
        <SuggestionSections
          suggestions={visibleSuggestions}
          busySuggestionId={busySuggestionId}
          onAcceptSuggestion={onAcceptSuggestion}
          onDiscussSuggestion={onDiscussSuggestion}
          onOpenSuggestionTask={onOpenSuggestionTask}
        />
      ) : null}
      {showMore && learningCard ? (
        <LearningNote card={learningCard} onOpenLearning={onOpenLearning} />
      ) : null}
    </section>
  );
}
