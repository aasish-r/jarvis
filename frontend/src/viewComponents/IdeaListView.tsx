import { Card, Chip, EmptyState, Heading, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";

export interface IdeaListViewItem {
  id: string;
  list_id: string;
  list_name: string;
  title: string;
  note?: string | null;
  url?: string | null;
  is_favourite: boolean;
}

export interface IdeaListViewList {
  id: string;
  name: string;
  count: number;
}

export interface IdeaListViewPayload extends Record<string, unknown> {
  query?: string | null;
  list_name?: string | null;
  matched?: boolean;
  total?: number;
  lists?: IdeaListViewList[];
  ideas?: IdeaListViewItem[];
}

function emptyCopy(payload: IdeaListViewPayload): string {
  if (payload.list_name) return `No favourites saved in “${payload.list_name}” yet.`;
  if (payload.query) return `Nothing of yours matched “${payload.query}”.`;
  return "No ideas saved yet.";
}

/**
 * Renders the `ideas.list` View Ref: the Assistant's `ideas.search` result.
 * Presentational only — writes happen on `/ideas` or through chat capabilities.
 */
export function IdeaListView({ payload }: ViewComponentProps<IdeaListViewPayload>) {
  const ideas = payload.ideas ?? [];
  const total = payload.total ?? ideas.length;

  if (!payload.matched || ideas.length === 0) {
    return (
      <div data-testid="ideas-list-view">
        <EmptyState>{emptyCopy(payload)}</EmptyState>
      </div>
    );
  }

  return (
    <div className="space-y-3" data-testid="ideas-list-view">
      <div className="flex items-baseline justify-between gap-3">
        <Heading variant="section">
          {payload.list_name ?? "Your ideas"}
        </Heading>
        <SectionLabel>
          {total} {total === 1 ? "idea" : "ideas"} · ideas.search
        </SectionLabel>
      </div>
      {payload.query ? (
        <Text variant="muted">Matching “{payload.query}”</Text>
      ) : null}
      <ul className="space-y-2">
        {ideas.map((idea) => (
          <Card
            as="li"
            key={idea.id}
            variant={idea.is_favourite ? "ai" : "default"}
            padding="sm"
          >
            <div className="flex items-start gap-2">
              {idea.is_favourite ? (
                <span
                  role="img"
                  aria-label="Favourite"
                  data-testid={`idea-star-${idea.id}`}
                  className="text-accent-gold"
                >
                  ★
                </span>
              ) : null}
              <div className="min-w-0 flex-1">
                <Text variant="body-strong">{idea.title}</Text>
                {idea.note ? (
                  <Text variant="muted" className="mt-0.5 block">
                    {idea.note}
                  </Text>
                ) : null}
                {idea.url ? (
                  <Text variant="label" className="mt-1 block text-accent-gold-dark">
                    {idea.url}
                  </Text>
                ) : null}
              </div>
              {idea.is_favourite ? (
                <Chip variant="gold" micro>
                  Favourite
                </Chip>
              ) : null}
            </div>
          </Card>
        ))}
      </ul>
    </div>
  );
}
