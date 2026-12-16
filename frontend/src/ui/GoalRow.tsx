import type { ReactNode } from "react";
import { formatMonthDay } from "../lib/dates";
import { Chip } from "./Chip";
import { cn } from "./cn";
import { LifeAreaChip } from "./LifeAreaChip";
import { Text } from "./Text";

/**
 * The one goal row (#580): a name that opens the goal, one quiet "why" line,
 * a meta line (status, life area, progress, dates), optional actions and any
 * nested content (habits, sub-goals). The Goals page, the Workspace list and
 * the Pane view all draw a goal through it, so a goal looks and acts the same
 * wherever it appears.
 *
 * The name is the row's one primary control (a button, so the keyboard can
 * reach it). When `onOpen` is given the row's empty space opens the goal too,
 * while the actions and nested content keep their own targets. Dates
 * come in as ISO strings and are formatted here with `lib/dates`.
 */
export interface GoalRowProps {
  name: string;
  /** Makes the name a button that opens the goal; the row becomes clickable. */
  onOpen?(): void;
  /** Marks the open button `aria-current` (the Workspace's selected goal). */
  selected?: boolean;
  /** "— why it matters" line. */
  why?: string | null;
  /** Shown in a dim italic when `why` is empty (the Goals page prompt). */
  whyPrompt?: string;
  /** "Sub-goal of X" cue, already composed by the caller. */
  parentCue?: ReactNode;
  description?: string | null;
  status?: string;
  /** Hide the status chip while the goal is active (the Workspace). */
  hideActiveStatus?: boolean;
  lifeArea?: string;
  /** A progress or habit summary ("5 / 42 km"). */
  summary?: string | null;
  /** ISO date or timestamp the goal started; shows "Started: Nov 3". */
  startedAt?: string | null;
  /** ISO date of the target; shows "Target Nov 17". */
  deadline?: string | null;
  /** Edit / Activate / Delete buttons, right-aligned. */
  actions?: ReactNode;
  /** A line under the meta, for example "Confirm in the conversation." */
  note?: ReactNode;
  /** Habits, nested sub-goals. */
  children?: ReactNode;
  testId?: string;
  className?: string;
}

function LifeAreaTag({ lifeArea }: { lifeArea: string }) {
  if (lifeArea === "work" || lifeArea === "personal") {
    return <LifeAreaChip lifeArea={lifeArea} />;
  }
  return (
    <Chip size="sm" micro>
      {lifeArea}
    </Chip>
  );
}

export function GoalRow({
  name,
  onOpen,
  selected = false,
  why,
  whyPrompt,
  parentCue,
  description,
  status,
  hideActiveStatus = false,
  lifeArea,
  summary,
  startedAt,
  deadline,
  actions,
  note,
  children,
  testId,
  className,
}: GoalRowProps) {
  const showStatus = status && !(hideActiveStatus && status === "active");
  const inactive = Boolean(status) && status !== "active";
  const nameNode = onOpen ? (
    <button
      type="button"
      onClick={onOpen}
      className="block min-h-11 max-w-full rounded-lg py-2 text-left text-prose text-text-primary hover:underline focus-visible:outline-2"
    >
      {name}
    </button>
  ) : (
    <Text as="span" variant="body" className="block py-2 wrap-anywhere">
      {name}
    </Text>
  );
  const hasMeta = showStatus || lifeArea || summary || startedAt || deadline;

  return (
    <div
      data-testid={testId}
      aria-current={selected ? "true" : undefined}
      onClick={
        onOpen
          ? (event) => {
              // A click on the row's empty space opens the goal; a click on
              // any control inside it (name, actions, habits) keeps its own.
              if ((event.target as HTMLElement).closest("button, a, input"))
                return;
              onOpen();
            }
          : undefined
      }
      className={cn(
        "relative min-h-14 rounded-lg px-3 py-1",
        onOpen && "cursor-pointer transition-colors hover:bg-bg-hover",
        selected && "bg-bg-hover",
        inactive && "opacity-70",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          {nameNode}
          {parentCue ? (
            <Text as="p" variant="muted">
              {parentCue}
            </Text>
          ) : null}
          {description ? (
            <Text as="p" variant="prose" className="mt-0.5">
              {description}
            </Text>
          ) : null}
          {why ? (
            <Text as="p" variant="quote" tone="muted" className="mt-0.5">
              — {why}
            </Text>
          ) : whyPrompt ? (
            <Text as="p" variant="quote" tone="dim" className="mt-0.5">
              {whyPrompt}
            </Text>
          ) : null}
          {hasMeta ? (
            <div className="mb-1 mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-body-sm text-text-dim">
              {showStatus ? (
                <Chip size="sm" micro>
                  {status.replace(/_/g, " ")}
                </Chip>
              ) : null}
              {lifeArea ? <LifeAreaTag lifeArea={lifeArea} /> : null}
              {summary ? <span>{summary}</span> : null}
              {startedAt ? (
                <span>Started: {formatMonthDay(startedAt)}</span>
              ) : null}
              {deadline ? (
                <span>
                  {startedAt ? "· " : ""}Target
                  {startedAt ? ":" : ""} {formatMonthDay(deadline)}
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
        {actions ? (
          <div className="flex shrink-0 items-center gap-1">{actions}</div>
        ) : null}
      </div>
      {note ? (
        <Text as="p" variant="muted">
          {note}
        </Text>
      ) : null}
      {children ? <div>{children}</div> : null}
    </div>
  );
}
