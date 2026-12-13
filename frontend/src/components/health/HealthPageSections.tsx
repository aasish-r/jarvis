import { Link } from "react-router-dom";
import { Button, Card, Heading, Text } from "../../ui";
import type {
  HealthAttentionRow,
  HealthHiddenCard,
  HealthResolvedCondition,
  HealthTodayFigure,
} from "../../types/healthPage";

interface NeedsAttentionProps {
  rows: HealthAttentionRow[];
  /** `?profile=…` suffix so a brief opens on the record being viewed. */
  profileQuery: string;
  onOpenCard: (key: string) => void;
}

/** At most 3 rows, each linking to its card or visit brief. Absent when empty. */
export function NeedsAttention({
  rows,
  profileQuery,
  onOpenCard,
}: NeedsAttentionProps) {
  if (rows.length === 0) return null;
  return (
    <Card as="section" variant="high" aria-label="Needs attention">
      <Heading variant="rail">Needs attention</Heading>
      <ul className="mt-2 space-y-1">
        {rows.slice(0, 3).map((row, index) => (
          <li key={`${row.brief_id ?? row.card_key ?? "row"}-${index}`}>
            {row.brief_id ? (
              <Link
                to={`/health/visit-brief?brief=${encodeURIComponent(row.brief_id)}${profileQuery}`}
                className="text-body-sm text-text-primary underline underline-offset-2"
              >
                {row.text}
              </Link>
            ) : row.card_key ? (
              <Button
                variant="text"
                onClick={() => onOpenCard(row.card_key as string)}
              >
                {row.text}
              </Button>
            ) : (
              <Text variant="body">{row.text}</Text>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Up to 4 figures, goal-linked ones first (the server orders them). */
export function TodayLine({
  figures,
  onOpenCard,
}: {
  figures: HealthTodayFigure[];
  onOpenCard: (key: string) => void;
}) {
  if (figures.length === 0) return null;
  return (
    <p
      aria-label="Today"
      className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-body-sm text-text-secondary"
    >
      <span className="text-xs font-medium text-text-dim">Today</span>
      {figures.slice(0, 4).map((figure, index) => (
        <span key={`${figure.text}-${index}`} className="flex items-baseline">
          {index > 0 ? (
            <span aria-hidden className="mr-2 text-text-dim">
              ·
            </span>
          ) : null}
          {figure.card_key ? (
            <Button
              variant="text"
              className="text-text-secondary"
              onClick={() => onOpenCard(figure.card_key as string)}
            >
              {figure.text}
            </Button>
          ) : (
            figure.text
          )}
        </span>
      ))}
    </p>
  );
}

/** "Hidden: Food · Sleep · Show" — Show brings a card back. */
export function HiddenLine({
  hidden,
  onShow,
}: {
  hidden: HealthHiddenCard[];
  onShow: (key: string) => void;
}) {
  if (hidden.length === 0) return null;
  return (
    <p className="flex flex-wrap items-baseline gap-x-2 text-body-sm text-text-muted">
      <span>Hidden: {hidden.map((card) => card.title).join(", ")}</span>
      {hidden.map((card) => (
        <Button
          key={card.key}
          variant="text"
          aria-label={`Show ${card.title}`}
          onClick={() => onShow(card.key)}
        >
          {hidden.length > 1 ? `Show ${card.title}` : "Show"}
        </Button>
      ))}
    </p>
  );
}

/** "Resolved: Knee ache · Reopen": one quiet line under the cards (Done conditions). */
export function ResolvedLine({
  resolved,
  onReopen,
}: {
  resolved: HealthResolvedCondition[];
  onReopen?: (id: string) => void;
}) {
  if (resolved.length === 0) return null;
  return (
    <p className="flex flex-wrap items-baseline gap-x-2 text-body-sm text-text-muted">
      <span>Resolved: {resolved.map((item) => item.title).join(", ")}</span>
      {onReopen
        ? resolved.map((item) => (
            <Button
              key={item.id}
              variant="text"
              aria-label={`Reopen ${item.title}`}
              onClick={() => onReopen(item.id)}
            >
              {resolved.length > 1 ? `Reopen ${item.title}` : "Reopen"}
            </Button>
          ))
        : null}
    </p>
  );
}

const DAY_ONE_EXAMPLES = [
  "“Had oats and coffee for breakfast”",
  "“Weighed 72.4 kg this morning”",
  "“Slept 7 hours, woke up once”",
  "“Knee ache since Monday, about a 3”",
];

/** Shown alone when there is no health data at all. */
export function DayOneCard({ isOwner }: { isOwner: boolean }) {
  return (
    <Card as="section" aria-label="Get started">
      <Heading variant="section">Nothing here yet</Heading>
      <Text variant="body" tone="secondary" className="mt-1">
        {isOwner
          ? "Health fills in as you tell Jarvis. Try saying:"
          : "Nothing has been shared on this record yet."}
      </Text>
      {isOwner ? (
        <>
          <ul className="mt-2 space-y-1">
            {DAY_ONE_EXAMPLES.map((example) => (
              <li key={example}>
                <Text variant="body">{example}</Text>
              </li>
            ))}
          </ul>
          <Text variant="label" tone="muted" className="mt-3">
            Or bring steps, sleep and workouts in from{" "}
            <Link
              to="/settings/connections"
              className="text-accent-umber underline underline-offset-2"
            >
              Health Connect
            </Link>
            .
          </Text>
        </>
      ) : null}
    </Card>
  );
}
