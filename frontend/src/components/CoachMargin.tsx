import { useState } from "react";
import type {
  BoardLearningCard,
  BoardObservation,
  BoardSuggestion,
} from "../api/coaching";
import { Button, SectionLabel, Text } from "../ui";

export interface CoachMarginProps {
  /** `mobile` renders a slim strip with the rest behind a disclosure. */
  layout?: "desktop" | "mobile";
  observation: BoardObservation | null;
  ambientLine: string | null;
  suggestions: BoardSuggestion[];
  learningCard: BoardLearningCard | null;
  more: boolean;
  /** The suggestion whose capture is in flight, if any. */
  busySuggestionId?: string | null;
  onDismiss(): void;
  onClearAmbient(): void;
  onReplyInChat(line: string): void;
  onAcceptSuggestion(suggestion: BoardSuggestion): void;
  /** Opens the learning's evidence; wired when the Learnings surface lands. */
  onOpenLearning?(card: BoardLearningCard): void;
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
      role="status"
      aria-live="polite"
      className="flex flex-col gap-1 rounded-md border border-border-subtle bg-bg-card p-2"
    >
      <Text as="p" variant="body-strong">
        {observation.statement}
      </Text>
      <Text as="p" variant="body">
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

function AmbientNote({
  line,
  onReplyInChat,
  onClearAmbient,
}: {
  line: string;
  onReplyInChat(line: string): void;
  onClearAmbient(): void;
}) {
  return (
    <div
      data-testid="coach-ambient"
      role="status"
      aria-live="polite"
      className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-md border border-dashed border-accent-gold-soft bg-accent-gold-pale/40 p-2"
    >
      <Text variant="quote" className="min-w-0 flex-1">
        {line}
      </Text>
      <Button variant="text" size="sm" onClick={() => onReplyInChat(line)}>
        Reply in chat
      </Button>
      <Button variant="text" size="sm" onClick={onClearAmbient}>
        Dismiss coach line
      </Button>
    </div>
  );
}

function SuggestionList({
  suggestions,
  busySuggestionId,
  onAcceptSuggestion,
}: {
  suggestions: BoardSuggestion[];
  busySuggestionId?: string | null;
  onAcceptSuggestion(suggestion: BoardSuggestion): void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <SectionLabel>Possible cards</SectionLabel>
      {suggestions.slice(0, 2).map((suggestion) => (
        <div
          key={suggestion.id}
          data-testid="coach-suggestion"
          className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-md border border-border-subtle bg-bg-card px-2 py-1.5"
        >
          <Text variant="body-strong">{suggestion.title}</Text>
          <Text variant="dim" className="min-w-0 flex-1">
            {suggestion.reason}
          </Text>
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Accept ${suggestion.title}`}
            disabled={busySuggestionId === suggestion.id}
            onClick={() => onAcceptSuggestion(suggestion)}
          >
            Accept
          </Button>
        </div>
      ))}
    </div>
  );
}

function LearningNote({
  card,
  onOpenLearning,
}: {
  card: BoardLearningCard;
  onOpenLearning?(card: BoardLearningCard): void;
}) {
  return (
    <div
      data-testid="coach-learning"
      className="relative flex flex-col gap-0.5 rounded-md border border-border-default bg-note-cream p-2"
    >
      {/* A paper "tape" marks this as a found learning, not a quote slot. */}
      <span
        aria-hidden="true"
        className="absolute -top-1 left-4 h-1 w-8 rounded-sm bg-accent-gold-soft"
      />
      <SectionLabel>Learning</SectionLabel>
      <Text variant="body-strong">{card.title}</Text>
      <Text as="p" variant="body" className="line-clamp-2">
        {card.lesson}
      </Text>
      <div className="flex items-center gap-2">
        <Text variant="micro">
          {card.evidence_count} reflections · {card.source_date}
        </Text>
        {onOpenLearning ? (
          <Button
            variant="text"
            size="sm"
            className="self-start"
            onClick={() => onOpenLearning(card)}
          >
            Open evidence
          </Button>
        ) : null}
      </div>
    </div>
  );
}

/**
 * The coach's quiet margin: at most one grounded observation, one ephemeral
 * line, two proposal cards and one taped learning. Everything here is server
 * copy over the user's own data; the margin never measures or scolds.
 *
 * On the phone this is a slim strip (observation + ambient line); the
 * suggestions and learning sit behind "More from coach" so TODAY stays the
 * first thing under the nav.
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
  onClearAmbient,
  onReplyInChat,
  onAcceptSuggestion,
  onOpenLearning,
}: CoachMarginProps) {
  const [moreOpen, setMoreOpen] = useState(false);
  const hasMore = suggestions.length > 0 || Boolean(learningCard);
  const empty = !observation && !ambientLine && !hasMore;
  if (empty) return null;

  const mobile = layout === "mobile";
  const showMore = !mobile || moreOpen;

  return (
    <section
      data-testid="coach-margin"
      data-layout={layout}
      aria-label="Coach"
      className="flex flex-col gap-2 rounded-md border border-border-subtle bg-bg-page p-2"
    >
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Coach</SectionLabel>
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
      {ambientLine ? (
        <AmbientNote
          line={ambientLine}
          onReplyInChat={onReplyInChat}
          onClearAmbient={onClearAmbient}
        />
      ) : null}
      {showMore && suggestions.length > 0 ? (
        <SuggestionList
          suggestions={suggestions}
          busySuggestionId={busySuggestionId}
          onAcceptSuggestion={onAcceptSuggestion}
        />
      ) : null}
      {showMore && learningCard ? (
        <LearningNote card={learningCard} onOpenLearning={onOpenLearning} />
      ) : null}
    </section>
  );
}
