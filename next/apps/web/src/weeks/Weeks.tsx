// The weeks: one row a week, five weekday cells and a wide weekend. Colour = a want. Dotted = "I don't know".
// Every block is a layout element keyed by its piece, so when a try moves a piece the same block glides to
// its new day (transform only), and a piece that loses its place can fly into the sheet under the same key.
import type { Day, Hue, Piece } from "days";
import { motion, type Transition } from "motion/react";
import { type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useCallback } from "react";
import { blockClass } from "../ui/Block.tsx";
import { type Box, headerTemplate, type Row } from "./layout.ts";
import { cash, dayLong, dayWords, short, signed, spanWords, weekendWords } from "./words.ts";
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
  /** A block was tapped or pressed with a key. `small`: too small to carry its name; `monday`: its week. */
  onPiece?: (piece: Piece, viaKey: boolean, small?: boolean, monday?: Day) => void;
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
  /** The week opened in place, by its Monday: each day on its own line, every name and hour readable. */
  open?: Day | null;
  /** Open a week (its Monday) or close it (null). Left out while a block is held or a day is being picked. */
  onWeek?: (monday: Day | null) => void;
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
  open,
  onWeek,
  ...rest
}: WeeksProps & { row: Row; order: number; onKey: (e: KeyboardEvent<HTMLElement>) => void }) {
  const drop = targets?.has(row.saturday);
  const here = over === row.saturday;
  const holding = targets != null;
  const isOpen = open === row.monday && onWeek != null;
  const label = onWeek ? (
    <button
      type="button"
      className="wk-label wk-label--button"
      aria-expanded={isOpen}
      aria-label={`Week of ${short(row.monday)}`}
      onClick={() => onWeek(isOpen ? null : row.monday)}
    >
      {short(row.monday)}
    </button>
  ) : (
    <span className="wk-label">{short(row.monday)}</span>
  );
  if (isOpen) return <OpenWeek row={row} label={label} order={order} {...rest} onWeek={onWeek} />;
  return (
    <motion.div
      layout="position"
      transition={{ layout: glide }}
      className="wk-row"
      data-sat={row.saturday}
      data-over={here || undefined}
      data-holding={holding || undefined}
      style={rowStyle(row)}
    >
      {label}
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
        <Block key={b.id} box={b} order={order} picking={onDay != null} monday={row.monday} {...rest} />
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
          onFocus={(e) => {
            // Keyboard focus previews. A press focuses too, and a preview then would grow the sheet over the
            // weekend between press and release, so the press would never land.
            const el = e.currentTarget;
            if (!el.matches(":focus-visible")) return;
            onOver?.(row.saturday);
            // The sheet grows with the preview and the weeks shrink: keep the weekend being looked at in sight.
            requestAnimationFrame(() => requestAnimationFrame(() => el.scrollIntoView({ block: "nearest" })));
          }}
          onKeyDown={onKey}
          // A mouse previews on hover only beside the sheet: under it, the growing sheet would cover the weekend
          // being pointed at, so a narrow window waits for the click.
          onPointerEnter={(e) =>
            e.pointerType === "mouse" && matchMedia("(min-width: 880px)").matches && onOver?.(row.saturday)
          }
        />
      )}
    </motion.div>
  );
}

/** Lanes no thinner than a line of small type: a row with three things on a day grows to hold them. */
const LANE = 19;
function rowStyle(row: Row): CSSProperties {
  const style: Record<string, string> = { gridTemplateColumns: row.template };
  if (row.lanes > 1) style["--wk-rh"] = `max(var(--wk-h), ${row.lanes * LANE + (row.lanes - 1) * 2}px)`;
  return style as CSSProperties;
}

/** "Salary +₹61,000", "Card bill −₹18,430", "ICICI Bank account ••5530 had ₹41,260". */
function moneyWords(p: Piece): { shown: string; said: string } {
  const a = p.item.amount;
  if (typeof a !== "number") return { shown: p.item.title, said: p.item.title };
  if (p.item.have) return { shown: `${p.item.title} had ${cash(a)}`, said: `${p.item.title} had ${cash(a)}` };
  return {
    shown: `${p.item.title} ${signed(a)}`,
    said: `${p.item.title}, ${cash(Math.abs(a))} ${a < 0 ? "going out" : "coming in"}`,
  };
}

/**
 * One week opened in place: a line a day, each block with its name and its hours. The blocks are the same
 * layout elements as in the closed row, so they glide from their cells to their lines and back.
 */
function OpenWeek({
  row,
  label,
  order,
  onWeek,
  ...rest
}: Omit<WeeksProps, "rows"> & { row: Row; label: ReactNode; order: number }) {
  const shown = row.boxes.filter((b) => b.piece);
  return (
    <motion.div
      layout="position"
      transition={{ layout: glide }}
      className="wk-row wk-week"
      data-sat={row.saturday}
      role="group"
      aria-label={`Week of ${short(row.monday)}`}
    >
      {label}
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: a tap anywhere closes it; keys use the week's own button or Escape */}
      <ol
        className="wk-days"
        onClick={(e) => {
          if (!(e.target as HTMLElement).closest("button")) onWeek?.(null);
        }}
      >
        {row.days.map((day, i) => {
          const here = shown.filter((b) => b.from === day);
          const money = row.money.filter((p) => p.from === day);
          const on = row.boxes.some((b) => b.piece && b.from <= day && b.to >= day) || money.length > 0;
          return (
            <li
              key={day}
              className="wk-day"
              data-today={row.today === i || undefined}
              data-past={row.today > i || undefined}
            >
              <span className="wk-day__name">{dayWords(day).replace(/ \w+$/, "")}</span>
              <span className="wk-day__things">
                {here.map((b) => (
                  <Block key={b.id} box={{ ...b, named: true }} order={order} line {...rest} only={null} />
                ))}
                {money.map((p) => {
                  const w = moneyWords(p);
                  return (
                    <button
                      key={p.key}
                      type="button"
                      className="wk-money"
                      aria-label={`${w.said}, ${dayLong(day)}`}
                      onClick={(e) => rest.onPiece?.(p, e.detail === 0)}
                    >
                      {w.shown}
                    </button>
                  );
                })}
                {!on && (
                  <span className="wk-day__none">
                    <span className="j-hidden">Nothing I know of</span>
                  </span>
                )}
              </span>
            </li>
          );
        })}
      </ol>
    </motion.div>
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
  line,
  monday,
}: Omit<WeeksProps, "rows"> & { box: Box; order: number; picking?: boolean; line?: boolean; monday?: Day }) {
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
      !line && box.open.start && "wk-open-start",
      !line && box.open.end && "wk-open-end",
      line && "wk-line",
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
      onClick={(e) => onPiece?.(p, e.detail === 0, !box.named, monday)}
    >
      {box.named && (
        <motion.span layout="position" transition={{ layout: glide }} className="wk-name">
          {p.item.title}
        </motion.span>
      )}
      {line && <span className="wk-aside">{lineAside(p, box)}</span>}
      {shut && <span className="wk-shut" aria-hidden="true" />}
    </motion.button>
  );
}

/** Beside a name in an opened week: its hours, or the days it runs to. */
function lineAside(p: Piece, box: Box): string {
  const hours = p.item.hours;
  if (hours) return `${hours} h`;
  if (box.to !== box.from) return `to ${dayWords(box.to).split(" ")[0]}`;
  return "";
}

/** "Saturday 9 January, Long runs on it": a day to pick, with what it already holds. */
function pickLabel(row: Row, day: Day): string {
  const on = row.boxes.filter((b) => b.piece && b.from <= day && b.to >= day).map((b) => b.piece?.item.title as string);
  return on.length ? `${dayLong(day)}, ${[...new Set(on)].join(" and ")} on it` : dayLong(day);
}
