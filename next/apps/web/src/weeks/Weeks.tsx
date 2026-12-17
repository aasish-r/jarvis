// The weeks: one row a week, five weekday cells and a wide weekend. Colour = a want. Dotted = "I don't know".
// Every block is a layout element keyed by its piece, so when a try moves a piece the same block glides to
// its new day (transform only), and a piece that loses its place can fly into the sheet under the same key.
import type { Day, Hue, Piece } from "days";
import { motion, type Transition } from "motion/react";
import { type CSSProperties, type KeyboardEvent, type PointerEvent, useCallback } from "react";
import { blockClass } from "../ui/Block.tsx";
import { type Box, headerTemplate, type Row } from "./layout.ts";
import { dayLong, short, spanWords, weekendWords } from "./words.ts";
import "./weeks.css";

/** Springs, not easings: quick to settle, a little give at the end. */
export const glide: Transition = { type: "spring", stiffness: 520, damping: 40, mass: 0.9 };
const lean: Transition = { type: "spring", stiffness: 380, damping: 18 };

export interface WeeksProps {
  rows: Row[];
  /** The colour of a want, by its id. */
  hue: (want: string) => Hue;
  /** Pieces the shown try moved: ringed, so the cost is still readable once the motion stops. */
  moved?: ReadonlySet<string>;
  /** While a block is held, pieces some weekend would push. They lift and lean in place. */
  leaning?: ReadonlyMap<string, Day>;
  /** ...and pieces a weekend's yes would land right on. They close up. */
  closed?: ReadonlyMap<string, Day>;
  /** Fade everything but this want. */
  only?: string | null;
  /** The yes being tried, if any: its block can be picked up again. */
  tryingId?: string;
  /** Weekends a held block can go to. Set while holding by tap or keyboard: each weekend becomes a button. */
  targets?: ReadonlySet<Day>;
  /** The weekend being shown under a held block. */
  over?: Day | null;
  /** Name of the held block, for the weekend buttons. */
  heldTitle?: string;
  /** A block was tapped or pressed with a key. */
  onPiece?: (piece: Piece, viaKey: boolean) => void;
  /** Pointer down on the tried block: the screen decides between a tap and a drag. */
  onPress?: (e: PointerEvent<HTMLElement>, piece: Piece) => void;
  onWeekend?: (saturday: Day) => void;
  onOver?: (saturday: Day | null) => void;
  onCancel?: () => void;
  /** Set while asking "When?": every day from today on becomes a button. */
  onDay?: ((day: Day) => void) | null;
  /** Piece keys that just arrived: they grow into place, a week at a time. */
  fresh?: ReadonlySet<string>;
  /** Piece keys a block is flying to from the say box: hidden until it lands. */
  landing?: ReadonlySet<string>;
}

export function Weeks(props: WeeksProps) {
  const { rows, targets, onCancel } = props;
  const order = rows.map((r) => r.saturday).filter((s) => targets?.has(s));

  // Arrow keys walk the weekends while a block is held; the screen previews each one as it gains focus.
  const onKey = useCallback(
    (e: KeyboardEvent<HTMLElement>) => {
      const sat = (e.target as HTMLElement).dataset.drop;
      if (!sat) return;
      const i = order.indexOf(sat);
      const go = (j: number) => {
        const next = order[Math.max(0, Math.min(order.length - 1, j))];
        if (next) document.querySelector<HTMLElement>(`[data-drop="${next}"]`)?.focus();
      };
      if (e.key === "ArrowDown") go(i + 1);
      else if (e.key === "ArrowUp") go(i - 1);
      else if (e.key === "Home") go(0);
      else if (e.key === "End") go(order.length - 1);
      else if (e.key === "Escape") onCancel?.();
      else return;
      e.preventDefault();
    },
    [order, onCancel],
  );

  return (
    <div className="wk">
      <div className="wk-head" style={{ gridTemplateColumns: headerTemplate }} aria-hidden="true">
        <span />
        {["M", "T", "W", "T", "F"].map((d, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: fixed five letters
          <span key={i}>{d}</span>
        ))}
        <span>weekend</span>
      </div>
      {rows.map((r, i) => (
        <WeekRow key={r.monday} row={r} order={i} onKey={onKey} {...props} />
      ))}
    </div>
  );
}

function WeekRow({
  row,
  targets,
  over,
  heldTitle,
  onWeekend,
  onOver,
  onKey,
  onDay,
  order,
  ...rest
}: WeeksProps & { row: Row; order: number; onKey: (e: KeyboardEvent<HTMLElement>) => void }) {
  const drop = targets?.has(row.saturday);
  const here = over === row.saturday;
  const holding = targets != null;
  return (
    <div
      className="wk-row"
      data-sat={row.saturday}
      data-over={here || undefined}
      data-holding={holding || undefined}
      style={{ gridTemplateColumns: row.template }}
    >
      <span className="wk-label">{short(row.monday)}</span>
      {row.weekdayCol.map((c, i) => {
        const day = row.days[i] as Day;
        const isToday = row.today === i;
        const past = row.today > i;
        return (
          <span
            key={day}
            className="wk-cell"
            data-today={isToday || undefined}
            data-past={past || undefined}
            data-busy={row.busy[i] || undefined}
            style={{ gridColumn: c }}
            aria-hidden="true"
          >
            {isToday ? Number(day.slice(8)) : null}
          </span>
        );
      })}
      {row.today >= 5 && (
        <span className="wk-today-end" style={{ gridColumn: row.weekendCol[row.today - 5] }} aria-hidden="true" />
      )}
      {row.boxes.map((b) => (
        <Block key={b.id} box={b} order={order} picking={onDay != null} {...rest} />
      ))}
      {onDay &&
        row.days.map((day, i) =>
          row.today > i ? null : (
            <button
              key={day}
              type="button"
              className="wk-pick"
              style={{ gridColumn: i < 5 ? row.weekdayCol[i] : row.weekendCol[i - 5] }}
              aria-label={pickLabel(row, day)}
              onClick={() => onDay(day)}
            />
          ),
        )}
      {drop && holding && (
        <button
          type="button"
          className="wk-drop"
          data-drop={row.saturday}
          aria-label={`Put ${heldTitle ?? "it"} on ${weekendWords(row.saturday)}`}
          aria-current={here || undefined}
          onClick={() => onWeekend?.(row.saturday)}
          onFocus={() => onOver?.(row.saturday)}
          onKeyDown={onKey}
          onPointerEnter={(e) => e.pointerType === "mouse" && onOver?.(row.saturday)}
        />
      )}
    </div>
  );
}

function Block({
  box,
  hue,
  moved,
  leaning,
  closed,
  only,
  tryingId,
  onPiece,
  onPress,
  fresh,
  landing,
  order,
  picking,
}: Omit<WeeksProps, "rows"> & { box: Box; order: number; picking?: boolean }) {
  const style = {
    gridColumn: box.col,
    "--lane": box.lane,
    "--lanes": box.lanes,
  } as CSSProperties;

  if (box.kind === "empty")
    return (
      <motion.span
        layout
        layoutId={box.id}
        transition={{ layout: glide }}
        className="wk-box wk-empty"
        style={style}
        aria-hidden="true"
      />
    );

  const p = box.piece as Piece;
  const mine = p.item.id === tryingId;
  const isMoved = moved?.has(p.key) ?? false;
  const leans = leaning?.has(p.key) ?? false;
  const shut = closed?.has(p.key) ?? false;
  const faded = only != null && p.want !== only;
  const cls = blockClass(
    { hue: hue(p.want) },
    [
      "wk-box",
      `wk-${box.kind}`,
      box.lanes > 1 && "wk-thin",
      box.named && "wk-named",
      mine && "wk-mine",
      isMoved && "wk-moved",
      leans && "wk-lean",
      faded && "wk-faded",
      box.open.start && "wk-open-start",
      box.open.end && "wk-open-end",
    ]
      .filter(Boolean)
      .join(" "),
  );
  const when = p.from === p.to ? dayLong(p.from) : spanWords(p.from, p.to);
  const label = `${p.item.title}, ${when}${isMoved ? `, moved from ${dayLong(p.was)}` : ""}${mine ? ". Drag to another weekend, or tap to pick it up" : ""}`;

  return (
    <motion.button
      type="button"
      layout
      layoutId={box.id}
      transition={{
        layout: glide,
        default: { ...lean, delay: fresh?.has(p.key) ? Math.min(0.6, 0.12 + order * 0.05) : 0 },
        opacity: { duration: 0.18, delay: fresh?.has(p.key) ? Math.min(0.6, 0.12 + order * 0.05) : 0 },
      }}
      initial={
        mine
          ? { opacity: 0, scale: 0.85 }
          : fresh?.has(box.id) || fresh?.has(p.key)
            ? { opacity: 0, scale: 0.3, y: -12 }
            : false
      }
      animate={{
        rotate: leans ? (box.kind === "part" ? -4 : -1.5) : 0,
        y: leans ? -3 : 0,
        opacity: landing?.has(box.id) ? 0 : faded ? 0.16 : 1,
        scale: 1,
      }}
      className={cls}
      style={style}
      aria-label={label}
      data-piece={box.id}
      tabIndex={faded || picking ? -1 : undefined}
      onPointerDown={mine && onPress ? (e) => onPress(e, p) : undefined}
      onClick={(e) => onPiece?.(p, e.detail === 0)}
    >
      {box.named && (
        <motion.span layout="position" transition={{ layout: glide }} className="wk-name">
          {p.item.title}
        </motion.span>
      )}
      {shut && <span className="wk-shut" aria-hidden="true" />}
    </motion.button>
  );
}

/** "Saturday 9 January, Long runs on it": a day to pick, with what it already holds. */
function pickLabel(row: Row, day: Day): string {
  const on = row.boxes.filter((b) => b.piece && b.from <= day && b.to >= day).map((b) => b.piece?.item.title as string);
  return on.length ? `${dayLong(day)}, ${[...new Set(on)].join(" and ")} on it` : dayLong(day);
}
