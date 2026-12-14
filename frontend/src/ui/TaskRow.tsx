import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type HTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
  type Ref,
} from "react";
import { cn } from "./cn";
import { IconButton } from "./IconButton";
import { MenuItem, MenuSeparator, Popover } from "./Popover";
import { Text } from "./Text";

/**
 * The one task row (#573): a complete circle, the title, one meta line, an
 * optional right-hand note and a "more" menu. Today's list, the whiteboard card
 * and the task summaries all draw a task through it, so a task looks and acts
 * the same wherever it appears.
 *
 * `state` carries the meaning, never colour alone: `done` draws a hand-drawn
 * strike through the title and a ticked circle, `skipped` dims the row and
 * dashes the circle.
 */
export type TaskRowState = "open" | "done" | "skipped";

export interface TaskRowMenuItem {
  key: string;
  label: string;
  onSelect(): void;
  danger?: boolean;
  disabled?: boolean;
  /** Draw a separator above this item. */
  separated?: boolean;
}

/**
 * `row` is the full 56px list row (Today). `compact` is the card form used by
 * the task cards, board cards, task summaries and the whiteboard: same parts,
 * top-aligned, bordered, sized by its content. The caller adds the surface
 * (background, border colour, radius) through `className`.
 */
export type TaskRowDensity = "row" | "compact";

/** Props a surface may put on the row's root element (drag, click, key, aria). */
export type TaskRowRootProps = HTMLAttributes<HTMLElement> &
  Record<`data-${string}`, string | number | boolean | undefined>;

export interface TaskRowProps {
  title: string;
  density?: TaskRowDensity;
  /** The root element: a list item by default; cards use `div` or `article`. */
  as?: "li" | "div" | "article";
  /** Merged onto the root for drag surfaces, click and key handling, ARIA. */
  rootProps?: TaskRowRootProps;
  rootRef?: Ref<HTMLElement>;
  style?: CSSProperties;
  /** Extra non-conflicting classes for the surface (colour, cursor, opacity). */
  className?: string;
  /** Leading slot, before the circle: a drag handle. */
  dragHandle?: ReactNode;
  /** A small line above the title ("#42"). */
  eyebrow?: ReactNode;
  /** Draw no circle (a surface whose complete control lives in `actions`). */
  hideToggle?: boolean;
  /**
   * Keep a spacer where the circle would be, so a row with no complete control
   * (a missed day) still lines up with its neighbours.
   */
  toggleSpacer?: boolean;
  /** Whether pressing the circle on a done row reopens it (`aria-pressed`). */
  reopenable?: boolean;
  /** Make the title a button (opens the detail). */
  onTitleClick?(): void;
  /** Extra right-hand controls, after the note and before the menu. */
  actions?: ReactNode;
  /** Full-width content under the row (a footer strip, a pending hint). */
  footer?: ReactNode;
  /** Decoration laid over the row (tape, pin); rendered first, absolutely placed. */
  decor?: ReactNode;
  /** Strike style for done: the hand-drawn path, or a plain line-through. */
  strike?: "drawn" | "line";
  state?: TaskRowState;
  /** The quiet line under the title ("Work · Started"). */
  meta?: ReactNode;
  /** A short note on the right ("2h · carried 1 day"). */
  note?: ReactNode;
  /** Pressing the circle: complete when open, reopen when done. */
  onToggle?(): void;
  /** Label for the circle; defaults from the title and state. */
  toggleLabel?: string;
  busy?: boolean;
  menu?: TaskRowMenuItem[];
  menuLabel?: string;
  testId?: string;
}

function StrikeThrough() {
  return (
    <svg
      aria-hidden="true"
      data-testid="task-strike"
      className="pointer-events-none absolute inset-x-0 top-1/2 h-2 w-full -translate-y-1/2 text-text-muted"
      viewBox="0 0 100 8"
      preserveAspectRatio="none"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.4}
      strokeLinecap="round"
      vectorEffect="non-scaling-stroke"
    >
      <path d="M0 4.5 C 12 2.5, 22 6, 36 4 S 62 2.8, 76 4.6 S 94 3, 100 4" />
    </svg>
  );
}

function Circle({ state }: { state: TaskRowState }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex h-6 w-6 items-center justify-center rounded-pill border-[1.5px]",
        state === "done" && "border-border-strong bg-bg-button-primary",
        state === "open" && "border-text-nontext",
        state === "skipped" && "border-dashed border-text-nontext",
      )}
    >
      {state === "done" ? (
        <svg
          viewBox="0 0 24 24"
          className="h-4 w-4 text-text-oncard-dark"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.2}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 12.5 10 17.5 19 7" />
        </svg>
      ) : null}
    </span>
  );
}

function MoreIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill="currentColor"
      aria-hidden="true"
    >
      <circle cx="5" cy="12" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="19" cy="12" r="1.6" />
    </svg>
  );
}

/** The row's "more" menu: opens by mouse, keyboard or touch; arrows move focus. */
export function TaskRowMenu({
  items,
  label,
  alwaysVisible = false,
}: {
  items: TaskRowMenuItem[];
  label: string;
  alwaysVisible?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);

  useEffect(() => {
    if (!open) return;
    panelRef.current
      ?.querySelector<HTMLElement>('[role="menuitem"]:not(:disabled)')
      ?.focus();
  }, [open]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const enabled = Array.from(
      panelRef.current?.querySelectorAll<HTMLElement>(
        '[role="menuitem"]:not(:disabled)',
      ) ?? [],
    );
    if (enabled.length === 0) return;
    event.preventDefault();
    const index = enabled.indexOf(document.activeElement as HTMLElement);
    const step = event.key === "ArrowDown" ? 1 : -1;
    enabled[(index + step + enabled.length) % enabled.length]?.focus();
  }

  return (
    <div
      ref={anchorRef}
      className={cn(
        "shrink-0 transition-opacity focus-within:opacity-100 group-hover/row:opacity-100",
        alwaysVisible || open ? "opacity-100" : "opacity-0",
        "[@media(hover:none)]:opacity-100",
      )}
    >
      <IconButton
        label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <MoreIcon />
      </IconButton>
      <Popover
        open={open}
        onClose={close}
        anchorRef={anchorRef}
        align="end"
        width={208}
        panelRef={panelRef}
      >
        <div role="presentation" onKeyDown={onKeyDown}>
          {items.map((item) => (
            <div key={item.key} role="presentation">
              {item.separated ? <MenuSeparator /> : null}
              <MenuItem
                danger={item.danger}
                disabled={item.disabled}
                onClick={() => {
                  close();
                  item.onSelect();
                }}
              >
                {item.label}
              </MenuItem>
            </div>
          ))}
        </div>
      </Popover>
    </div>
  );
}

export function TaskRow({
  title,
  density = "row",
  as = "li",
  rootProps,
  rootRef,
  style,
  className,
  dragHandle,
  eyebrow,
  hideToggle = false,
  toggleSpacer = false,
  reopenable = true,
  onTitleClick,
  actions,
  footer,
  decor,
  strike = "drawn",
  state = "open",
  meta,
  note,
  onToggle,
  toggleLabel,
  busy = false,
  menu,
  menuLabel,
  testId,
}: TaskRowProps) {
  const circleLabel =
    toggleLabel ??
    (state === "done" ? `Mark ${title} not done` : `Complete ${title}`);
  const compact = density === "compact";
  const Root = as as "div";
  const titleText = (
    <Text
      as="span"
      variant="body"
      tone={state === "open" ? "primary" : "muted"}
      className={cn(
        "block wrap-anywhere",
        state === "done" && strike === "line" && "line-through",
      )}
    >
      {title}
    </Text>
  );
  return (
    <Root
      {...rootProps}
      ref={rootRef as Ref<HTMLDivElement>}
      style={style}
      data-testid={testId ?? "task-row"}
      data-state={state}
      className={cn(
        compact
          ? "group/row flex flex-wrap items-start gap-1 border p-2 transition-colors"
          : "group/row flex min-h-14 items-center gap-1 rounded-lg px-2 hover:bg-bg-hover focus-within:bg-bg-hover",
        state === "skipped" && "opacity-70",
        className,
      )}
    >
      {decor}
      {dragHandle}
      {hideToggle ? null : toggleSpacer ? (
        <span aria-hidden="true" className="h-11 w-11 shrink-0" />
      ) : (
        <IconButton
          label={circleLabel}
          aria-pressed={reopenable ? state === "done" : undefined}
          disabled={busy || !onToggle}
          onPointerDown={compact ? (e) => e.stopPropagation() : undefined}
          onKeyDown={compact ? (e) => e.stopPropagation() : undefined}
          onClick={
            compact
              ? (e) => {
                  e.stopPropagation();
                  onToggle?.();
                }
              : onToggle
          }
        >
          <Circle state={state} />
        </IconButton>
      )}
      <div className={cn("min-w-0 flex-1", compact ? "py-2.5" : "py-2")}>
        {eyebrow ? (
          <Text as="div" variant="muted">
            {eyebrow}
          </Text>
        ) : null}
        <span className="relative inline-block max-w-full">
          {onTitleClick ? (
            <button
              type="button"
              onClick={onTitleClick}
              className="block max-w-full text-left hover:text-accent-umber"
            >
              {titleText}
            </button>
          ) : (
            titleText
          )}
          {state === "done" && strike === "drawn" ? <StrikeThrough /> : null}
        </span>
        {meta ? (
          <Text as="div" variant="muted">
            {meta}
          </Text>
        ) : null}
      </div>
      {note ? (
        <Text
          as="span"
          variant="muted"
          className={cn("shrink-0 pr-1", compact && "pt-3")}
        >
          {note}
        </Text>
      ) : null}
      {actions}
      {menu && menu.length > 0 ? (
        <TaskRowMenu
          items={menu}
          label={menuLabel ?? `More for ${title}`}
          alwaysVisible={state === "skipped"}
        />
      ) : null}
      {footer ? <div className="w-full">{footer}</div> : null}
    </Root>
  );
}
