import {
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type HTMLAttributes,
} from "react";
import {
  IconButton,
  LifeAreaChip,
  MenuItem,
  MenuLabel,
  MenuSeparator,
  Popover,
  SectionLabel,
  TaskRow,
  Text,
  cn,
} from "../ui";
import type {
  BoardCard,
  BoardPlaceZone,
  BoardZone,
  NoteColor,
} from "../types/whiteboard";
import { occurrenceDayToken, repeatBadgeLabel } from "../lib/taskPresentation";

/**
 * Automatic zone tint. Warm paper only: TODAY butter, THIS WEEK sand,
 * SOMEDAY cream, CROSSED OFF faded (#218 card colours).
 */
const ZONE_TINT: Record<BoardZone, string> = {
  today: "border-accent-gold-soft bg-note-butter",
  this_week: "border-border-default bg-note-sand",
  someday: "border-border-subtle bg-note-cream",
  crossed_off: "border-border-subtle bg-bg-rail opacity-80",
};

/** The four-swatch override; null on a card falls back to the zone tint. */
const NOTE_TINT: Record<NoteColor, string> = {
  cream: "border-border-subtle bg-note-cream",
  butter: "border-accent-gold-soft bg-note-butter",
  clay: "border-border-default bg-note-clay",
  sage: "border-border-default bg-note-sage",
};

/** The phone list carries the same tint as a thin dot. */
const ZONE_DOT: Record<BoardZone, string> = {
  today: "bg-note-butter border border-accent-gold-soft",
  this_week: "bg-note-sand border border-border-default",
  someday: "bg-note-cream border border-border-default",
  crossed_off: "bg-bg-rail border border-border-default",
};

const NOTE_DOT: Record<NoteColor, string> = {
  cream: "bg-note-cream border border-border-default",
  butter: "bg-note-butter border border-accent-gold-soft",
  clay: "bg-note-clay border border-border-default",
  sage: "bg-note-sage border border-border-default",
};

const PLACE_LABELS: Record<BoardPlaceZone, string> = {
  today: "Today",
  this_week: "This week",
  someday: "Someday",
};

const NOTE_COLORS: NoteColor[] = ["cream", "butter", "clay", "sage"];

const NOTE_COLOR_LABELS: Record<NoteColor, string> = {
  cream: "Cream",
  butter: "Butter",
  clay: "Clay",
  sage: "Sage",
};

/**
 * The mockup's five settled tilts. Rotation is deterministic per card id, so
 * the board looks hand-placed but never re-shuffles between reads.
 */
const NOTE_TILTS = [-1.2, -0.6, 0, 0.6, 1.2];

function tiltFor(taskId: string): number {
  let hash = 0;
  for (let i = 0; i < taskId.length; i++) {
    hash = (hash * 31 + taskId.charCodeAt(i)) % 997;
  }
  return NOTE_TILTS[hash % NOTE_TILTS.length];
}

/** A `HH:MM` local done time from the contract's ISO timestamp. */
function formatDoneTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hours}:${minutes}`;
}

function carriedLabel(days: number): string {
  return days === 1 ? "carried 1 day" : `carried ${days} days`;
}

/**
 * The controls the surface wires onto one card. Every drag has a menu/button
 * equivalent here, so nothing on the board is drag-only.
 */
export interface WhiteboardCardHandlers {
  busy?: boolean;
  canMoveEarlier?: boolean;
  canMoveLater?: boolean;
  onOpen?(): void;
  onComplete?(): void;
  onRestore?(): void;
  onMoveEarlier?(): void;
  onMoveLater?(): void;
  onMoveTo?(zone: BoardPlaceZone): void;
  onColor?(color: NoteColor | null): void;
  onDelete?(): void;
}

interface Props {
  card: BoardCard;
  /** Canvas cards get the menu and drag handle; the phone list gets up/down. */
  layout?: "canvas" | "mobile";
  handlers?: WhiteboardCardHandlers;
  /**
   * dnd-kit pointer bindings for the whole note: pressing and holding anywhere
   * on the paper picks it up, not only its handle (#round 5).
   */
  dragSurfaceProps?: HTMLAttributes<HTMLElement>;
  /** dnd-kit keyboard/aria bindings, kept on the handle affordance. */
  dragHandleProps?: ButtonHTMLAttributes<HTMLButtonElement>;
  /** dnd-kit is mid-drag: the sticky straightens and lifts (#round 2). */
  dragging?: boolean;
}

/**
 * One board card: a Task rendered as a warm sticky note. The paper tint, tilt
 * and gold pin carry the mockup's physical feel; the zone label, reference,
 * strike and assistant tape still carry the actual meaning (never colour only).
 */
export function WhiteboardCard({
  card,
  layout = "canvas",
  handlers,
  dragSurfaceProps,
  dragHandleProps,
  dragging = false,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  // A right-click opens the same menu where the cursor is; the ⋯ button opens
  // it against its own anchor instead.
  const [menuPosition, setMenuPosition] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const menuAnchor = useRef<HTMLSpanElement>(null);
  const crossedOff = card.zone === "crossed_off";
  const assistant = card.added_by === "assistant";
  const canvas = layout === "canvas";
  const draggable = Boolean(dragSurfaceProps);
  const repeatBadge = repeatBadgeLabel(card);
  const dayToken = occurrenceDayToken(card);
  const effectiveTint = card.note_color
    ? NOTE_TINT[card.note_color]
    : ZONE_TINT[card.zone];
  const dotTint = card.note_color
    ? NOTE_DOT[card.note_color]
    : ZONE_DOT[card.zone];
  const otherZones: BoardPlaceZone[] = (
    ["today", "this_week", "someday"] as BoardPlaceZone[]
  ).filter((zone) => zone !== card.zone);
  const busy = handlers?.busy ?? false;
  const tilt = canvas ? tiltFor(card.task_id) : 0;
  const settled = Boolean(hovered || focused || dragging);
  const noteStyle: CSSProperties | undefined = canvas
    ? {
        transform: settled
          ? "rotate(0deg) translateY(-1px) scale(1.015)"
          : `rotate(${tilt}deg)`,
        transformOrigin: "50% 62%",
        transition: "transform 160ms ease-out, box-shadow 120ms ease-out",
        zIndex: settled ? 6 : undefined,
      }
    : undefined;

  function openMenu() {
    setMenuPosition(null);
    setMenuOpen(true);
  }

  function closeMenu() {
    setMenuOpen(false);
    setMenuPosition(null);
  }

  function choose(action: () => void) {
    closeMenu();
    action();
  }

  const completeButton =
    handlers?.onComplete && !crossedOff ? (
      <IconButton
        label={`Complete ${card.title}`}
        disabled={busy}
        // A press on a control is a click, never the start of a card drag.
        onPointerDown={(event) => event.stopPropagation()}
        onClick={handlers.onComplete}
        className="rounded-pill border border-border-default"
      >
        <span
          aria-hidden="true"
          className="h-2.5 w-2.5 rounded-pill border border-text-dim"
        />
      </IconButton>
    ) : null;
  const restoreButton =
    handlers?.onRestore && crossedOff ? (
      <IconButton
        label={`Restore ${card.title}`}
        disabled={busy}
        onClick={handlers.onRestore}
      >
        ↺
      </IconButton>
    ) : null;

  const actions =
    layout === "canvas" ? (
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        {completeButton}
        {restoreButton}
        {handlers ? (
          <span
            ref={menuAnchor}
            className="inline-flex"
            onPointerDown={(event) => event.stopPropagation()}
          >
            <IconButton
              label={`Card actions for ${card.reference}`}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={openMenu}
            >
              ⋯
            </IconButton>
          </span>
        ) : null}
      </div>
    ) : undefined;

  return (
    <>
      <TaskRow
        as="article"
        density="compact"
        rootProps={{
          ...dragSurfaceProps,
          "data-zone": card.zone,
          "data-note-color": card.note_color ?? "auto",
          "data-note-tilt": canvas ? tilt : 0,
          "aria-busy": busy || undefined,
          onClick: handlers?.onOpen
            ? (event) => {
                // A control is its own target: only a press on the paper body
                // opens the card. The menu lives in a portal, so its items
                // still bubble through this handler: the closest() guard
                // covers them.
                const target = event.target as HTMLElement;
                if (
                  target.closest("button, [role='menuitem'], [role='menu']")
                ) {
                  return;
                }
                handlers.onOpen?.();
              }
            : undefined,
          onContextMenu:
            canvas && handlers
              ? (event) => {
                  event.preventDefault();
                  setMenuPosition({ x: event.clientX, y: event.clientY });
                  setMenuOpen(true);
                }
              : undefined,
          onPointerEnter: () => setHovered(true),
          onPointerLeave: () => {
            setHovered(false);
            setFocused(false);
          },
          onFocus: () => setFocused(true),
          onBlur: () => setFocused(false),
        }}
        style={noteStyle}
        testId={`whiteboard-card-${card.task_id}`}
        title={card.title}
        state={crossedOff ? "done" : "open"}
        strike="line"
        hideToggle
        dragHandle={
          <>
            {layout === "mobile" ? (
              <span
                data-testid={`whiteboard-note-dot-${card.task_id}`}
                data-note-tint={card.note_color ?? "auto"}
                aria-hidden="true"
                className={cn("mt-4 h-2 w-2 shrink-0 rounded-pill", dotTint)}
              />
            ) : null}
            {dragHandleProps ? (
              <IconButton
                label={`Drag ${card.reference}`}
                className="cursor-grab active:cursor-grabbing"
                {...dragHandleProps}
              >
                ⠿
              </IconButton>
            ) : null}
          </>
        }
        eyebrow={<SectionLabel>{card.reference}</SectionLabel>}
        decor={
          <>
            {canvas && !crossedOff ? (
              assistant ? (
                // Paper tape, not colour, marks provenance — the footer says the rest.
                <span
                  aria-hidden="true"
                  data-testid="whiteboard-assistant-tape"
                  className="absolute -top-1.5 left-5 z-10 h-2 w-9 -rotate-2 rounded-sm border border-accent-umber/30 bg-accent-gold-pale"
                />
              ) : (
                <span
                  aria-hidden="true"
                  data-testid="whiteboard-card-pin"
                  className="absolute -top-1 left-1/2 z-10 h-2 w-2 -translate-x-1/2 rounded-pill bg-accent-gold-soft shadow-sm ring-1 ring-accent-umber/60"
                />
              )
            ) : null}
          </>
        }
        meta={
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <LifeAreaChip lifeArea={card.life_area} />
            {repeatBadge ? <Text variant="label">{repeatBadge}</Text> : null}
            {dayToken ? (
              <Text variant="label" aria-label={dayToken.ariaLabel}>
                {dayToken.label}
              </Text>
            ) : null}
            {card.estimated_minutes !== null ? (
              <Text variant="micro">{card.estimated_minutes} min</Text>
            ) : null}
            {card.carried_days > 0 ? (
              <Text variant="micro">{carriedLabel(card.carried_days)}</Text>
            ) : null}
            {card.deferred_count > 0 ? (
              <Text variant="micro">moved {card.deferred_count}×</Text>
            ) : null}
            {crossedOff && card.completed_at ? (
              <Text variant="micro">
                crossed off {formatDoneTime(card.completed_at)}
              </Text>
            ) : null}
            {assistant ? <Text variant="micro">Jarvis added this</Text> : null}
          </div>
        }
        actions={actions}
        footer={
          layout === "mobile" && handlers ? (
            <div className="mt-0.5 flex items-center gap-1 border-t border-border-subtle pt-1.5">
              {card.zone === "today" ? (
                <>
                  <IconButton
                    label={`Move ${card.title} earlier`}
                    disabled={busy || !handlers.canMoveEarlier}
                    onClick={handlers.onMoveEarlier}
                  >
                    ↑
                  </IconButton>
                  <IconButton
                    label={`Move ${card.title} later`}
                    disabled={busy || !handlers.canMoveLater}
                    onClick={handlers.onMoveLater}
                  >
                    ↓
                  </IconButton>
                </>
              ) : null}
              {!crossedOff && handlers.onComplete ? (
                <IconButton
                  label={`Complete ${card.title}`}
                  disabled={busy}
                  onClick={handlers.onComplete}
                  className="rounded-pill border border-border-default"
                >
                  <span
                    aria-hidden="true"
                    className="h-2.5 w-2.5 rounded-pill border border-text-dim"
                  />
                </IconButton>
              ) : null}
              {crossedOff && handlers.onRestore ? (
                <IconButton
                  label={`Restore ${card.title}`}
                  disabled={busy}
                  onClick={handlers.onRestore}
                >
                  ↺
                </IconButton>
              ) : null}
            </div>
          ) : null
        }
        className={cn(
          "relative rounded-sm shadow-sm",
          canvas && "w-full max-w-[320px] hover:shadow-floating",
          draggable && "cursor-grab select-none active:cursor-grabbing",
          effectiveTint,
          assistant && "border-dashed",
          dragging && "shadow-floating",
        )}
      />
      {layout === "canvas" && handlers ? (
        <Popover
          open={menuOpen}
          onClose={closeMenu}
          {...(menuPosition
            ? { x: menuPosition.x, y: menuPosition.y }
            : { anchorRef: menuAnchor })}
          width={190}
          role="menu"
        >
          <MenuLabel>{card.reference}</MenuLabel>
          {handlers.onOpen ? (
            <MenuItem onClick={() => choose(handlers.onOpen!)}>
              Open details
            </MenuItem>
          ) : null}
          {card.zone === "today" && handlers.onMoveEarlier ? (
            <MenuItem
              disabled={busy || !handlers.canMoveEarlier}
              onClick={() => choose(handlers.onMoveEarlier!)}
            >
              Move earlier
            </MenuItem>
          ) : null}
          {card.zone === "today" && handlers.onMoveLater ? (
            <MenuItem
              disabled={busy || !handlers.canMoveLater}
              onClick={() => choose(handlers.onMoveLater!)}
            >
              Move later
            </MenuItem>
          ) : null}
          {handlers.onMoveTo
            ? otherZones.map((zone) => (
                <MenuItem
                  key={zone}
                  onClick={() => choose(() => handlers.onMoveTo?.(zone))}
                >
                  Move to {PLACE_LABELS[zone]}
                </MenuItem>
              ))
            : null}
          {!crossedOff && handlers.onComplete ? (
            <MenuItem onClick={() => choose(handlers.onComplete!)}>
              Complete
            </MenuItem>
          ) : null}
          {crossedOff && handlers.onRestore ? (
            <MenuItem onClick={() => choose(handlers.onRestore!)}>
              Restore
            </MenuItem>
          ) : null}
          {!crossedOff && handlers.onColor ? (
            <>
              <MenuSeparator />
              <MenuLabel>Card colour</MenuLabel>
              <MenuItem
                active={card.note_color === null}
                onClick={() => choose(() => handlers.onColor?.(null))}
              >
                Automatic
              </MenuItem>
              {NOTE_COLORS.map((color) => (
                <MenuItem
                  key={color}
                  active={card.note_color === color}
                  onClick={() => choose(() => handlers.onColor?.(color))}
                >
                  <span
                    aria-hidden="true"
                    className={cn("h-2.5 w-2.5 rounded-pill", NOTE_DOT[color])}
                  />
                  {NOTE_COLOR_LABELS[color]}
                </MenuItem>
              ))}
            </>
          ) : null}
          {handlers.onDelete ? (
            <>
              <MenuSeparator />
              <MenuItem
                danger
                disabled={busy}
                onClick={() => choose(handlers.onDelete!)}
              >
                Delete
              </MenuItem>
            </>
          ) : null}
        </Popover>
      ) : null}
    </>
  );
}
