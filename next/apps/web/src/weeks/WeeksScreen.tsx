// The weeks with a sheet: pick up a yes, carry it over the weekends, and watch what it would take.
//
// The carried block follows the finger through a motion value (a transform, no React render per frame).
// React renders only when the weekend under it changes: the weeks then lay out that weekend's verdict and
// every block glides to its new place. Hit-testing uses row bands measured once at pick-up, so nothing reads
// layout while the finger moves.
import { accept, type Day, type Item, layOut, type Piece, tryYes, type Verdict } from "days";
import { animate, LayoutGroup, MotionConfig, motion, useMotionValue } from "motion/react";
import {
  type ReactNode,
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Block, blockClass } from "../ui/Block.tsx";
import { Chip } from "../ui/Chip.tsx";
import { hueOf } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { everyWeekend, quietCost, rangeFor, verdictFor, WEEKS } from "./cost.ts";
import { rows } from "./layout.ts";
import { TrySheet } from "./TrySheet.tsx";
import { Want } from "./Want.tsx";
import { Weeks } from "./Weeks.tsx";
import "./weeks.css";

export interface WeeksScreenProps {
  items: Item[];
  /** Every change, with the few words that say what changed (for the undo line). */
  onItems: (next: Item[], said: string) => void;
  today: Day;
  weeks?: number;
  /** Above the weeks: a name, a line of welcome. */
  top?: ReactNode;
  /** At the foot of the sheet: the say box, when there is one. */
  foot?: ReactNode;
  /** The words above the tray when nothing is being tried. Default: an invitation to try what's in it. */
  prompt?: ReactNode;
  /** Takes the place of the resting sheet: a step of starting, keeping, connecting. */
  panel?: ReactNode;
  /** Takes the place of any sheet, even a try or a want: a place the person can open at any time. */
  cover?: ReactNode;
  /** Something new being weighed before it joins the weeks: its cost shows, and Yes or No decides. */
  proposal?: Item | null;
  onProposal?: (yes: boolean) => void;
  /** The verdict on show changed (null: nothing is being tried). Not called while a block is still carried. */
  onVerdict?: (v: Verdict | null) => void;
  /** More for the try sheet, under the money line: asking for a missing figure. */
  tryExtra?: (v: Verdict) => ReactNode;
  /** More for one item in the want view: what left this device for it. */
  wantExtra?: (item: Item) => ReactNode;
  /** Every day becomes a button: the answer to "When?". */
  onDay?: ((day: Day) => void) | null;
  /** Items that just arrived: their blocks grow into place. */
  fresh?: ReadonlySet<string>;
  /** Pieces a block is flying to: hidden until it lands. */
  landing?: ReadonlySet<string>;
}

interface Hold {
  id: string;
  how: "drag" | "tap" | "key";
  /** Where it was tried before it was picked up, to go back to on cancel. */
  back: Day | null;
}

interface Grab {
  id: string;
  x: number;
  y: number;
  sx: number;
  sy: number;
  /** Where the pointer sits inside the block. */
  ox: number;
  oy: number;
  w: number;
  h: number;
  touch: boolean;
  started: boolean;
  back: Day | null;
  rows: { sat: Day; top: number; bottom: number }[];
  box: DOMRect | null;
  over: Day | null;
  raf: number;
}

const pop = { type: "spring", stiffness: 600, damping: 32 } as const;
const home = { type: "spring", stiffness: 420, damping: 34 } as const;
const buzz = (ms: number) => {
  if ("vibrate" in navigator) navigator.vibrate(ms);
};

export function WeeksScreen(props: WeeksScreenProps) {
  return (
    <MotionConfig reducedMotion="user">
      <LayoutGroup>
        <Screen {...props} />
      </LayoutGroup>
    </MotionConfig>
  );
}

function Screen(props: WeeksScreenProps) {
  const { items, onItems, today, weeks = WEEKS, top, foot, prompt: promptOver, panel, proposal, onProposal } = props;
  const { onVerdict, tryExtra, wantExtra, onDay, fresh, landing, cover } = props;
  const range = useMemo(() => rangeFor(today, weeks), [today, weeks]);
  const byId = useMemo(() => new Map(items.map((i) => [i.id, i])), [items]);
  const hue = useCallback((want: string) => hueOf(byId.get(want)), [byId]);
  const tray = useMemo(() => items.filter((i) => !i.yes && i.of == null && !i.have), [items]);
  /** Wants with no day and nothing under them: they wait, in the person's own words. */
  const undated = useMemo(
    () =>
      items.filter(
        (i) =>
          i.yes && i.of == null && i.when == null && !i.have && i.amount == null && !items.some((p) => p.of === i.id),
      ),
    [items],
  );

  const [hold, setHold] = useState<Hold | null>(null);
  const [over, setOver] = useState<Day | null>(null);
  const [tried, setTried] = useState<{ id: string; sat: Day } | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [float, setFloat] = useState<{ id: string; w: number; h: number } | null>(null);

  const tryingId = hold?.id ?? tried?.id;
  const trying = tryingId ? byId.get(tryingId) : undefined;
  const costs = useMemo(() => (trying ? everyWeekend(items, trying, range) : null), [items, trying, range]);
  const shownSat = hold ? over : (tried?.sat ?? null);
  const shownCost = shownSat ? costs?.get(shownSat) : undefined;
  const weekendVerdict = useMemo(
    () => (shownCost ? verdictFor(items, shownCost, range) : null),
    [items, shownCost, range],
  );
  const proposed = useMemo(
    () => (proposal && !hold ? tryYes(items, proposal, range) : null),
    [items, proposal, hold, range],
  );
  const verdict = proposed ?? weekendVerdict;
  const base = useMemo(() => layOut(items, range), [items, range]);
  const shown = verdict?.weeks ?? base;
  const weekRows = useMemo(() => rows(shown.pieces, range, tryingId), [shown, range, tryingId]);
  const moved = useMemo(() => new Set(verdict?.moved.map((p) => p.key)), [verdict]);
  const quiet = useMemo(
    () => (hold && costs && trying ? quietCost(costs, base, trying) : null),
    [hold, costs, base, trying],
  );
  const leaning = useMemo(() => {
    if (!quiet) return undefined;
    return new Map([...quiet.lean].filter(([key, sat]) => sat !== shownSat && !moved.has(key)));
  }, [quiet, shownSat, moved]);
  const closed = useMemo(
    () => (quiet ? new Map([...quiet.closed].filter(([, sat]) => sat !== shownSat)) : undefined),
    [quiet, shownSat],
  );
  const targets = useMemo(() => (costs ? new Set(costs.keys()) : null), [costs]);

  // The latest values, for handlers that live outside React's render (pointer moves, animation frames).
  const live = useRef({ targets, tried, hold });
  live.current = { targets, tried, hold };

  const scroller = useRef<HTMLDivElement>(null);
  const yesRef = useRef<HTMLButtonElement>(null);
  const fx = useMotionValue(0);
  const fy = useMotionValue(0);
  /** How far above the finger the carried block rides; springs up on pick-up rather than jumping. */
  const rise = useMotionValue(0);
  const grab = useRef<Grab | null>(null);
  const justDragged = useRef(false);
  const keyDrop = useRef(false);

  const cancelHold = useCallback(() => {
    const h = live.current.hold;
    if (h?.back) setTried({ id: h.id, sat: h.back });
    setHold(null);
    setOver(null);
  }, []);

  // --- dragging -----------------------------------------------------------------------------------------

  const drag = useMemo(() => {
    const measure = (k: Grab) => {
      const sc = scroller.current;
      if (!sc) return;
      k.box = sc.getBoundingClientRect();
      const gap = 4;
      k.rows = [...sc.querySelectorAll<HTMLElement>("[data-sat]")].map((el) => {
        const r = el.getBoundingClientRect();
        const t = r.top - (k.box?.top ?? 0) + sc.scrollTop;
        return { sat: el.dataset.sat as Day, top: t - gap, bottom: t + r.height + gap };
      });
    };

    const tick = () => {
      const k = grab.current;
      const sc = scroller.current;
      if (!k?.started || !sc || !k.box) return;
      // On a touchscreen the block rides above the finger, so the finger never hides the week it is over.
      const lift = rise.get();
      const left = k.x - k.ox;
      const topY = k.y - k.oy - lift;
      fx.set(left);
      fy.set(topY);
      const hx = k.x;
      const hy = topY + k.h / 2;
      const b = k.box;
      const edge = 56;
      let v = 0;
      if (hy < b.top + edge && hy > b.top - 80) v = -(b.top + edge - hy) / 3;
      else if (hy > b.bottom - edge && hy < b.bottom + 120) v = (hy - (b.bottom - edge)) / 3;
      if (v) sc.scrollTop += Math.max(-20, Math.min(20, v));
      let sat: Day | null = null;
      if (hx >= b.left && hx <= b.right && hy >= b.top && hy <= b.bottom) {
        const y = hy - b.top + sc.scrollTop;
        const row = k.rows.find((r) => y >= r.top && y < r.bottom);
        if (row && live.current.targets?.has(row.sat)) sat = row.sat;
      }
      if (sat !== k.over) {
        k.over = sat;
        setOver(sat);
        if (sat && k.touch) buzz(5);
      }
      k.raf = requestAnimationFrame(tick);
    };

    const start = (k: Grab) => {
      k.started = true;
      justDragged.current = true;
      measure(k);
      fx.set(k.x - k.ox);
      fy.set(k.y - k.oy);
      setFloat({ id: k.id, w: k.w, h: k.h });
      setHold({ id: k.id, how: "drag", back: k.back });
      setTried(null);
      setFocus(null);
      k.over = k.back;
      setOver(k.back);
      rise.set(0);
      if (k.touch) {
        animate(rise, k.h / 2 + 34, pop);
        buzz(8);
      }
      k.raf = requestAnimationFrame(tick);
    };

    const end = (drop: boolean) => {
      const k = grab.current;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", esc);
      grab.current = null;
      if (!k?.started) return;
      cancelAnimationFrame(k.raf);
      setTimeout(() => {
        justDragged.current = false;
      }, 0);
      const sat = drop ? k.over : k.back;
      if (sat) {
        setTried({ id: k.id, sat });
        setHold(null);
        setOver(null);
        setFloat(null);
        if (k.touch) buzz(12);
        return;
      }
      // Let go away from the weeks: it springs home to the tray.
      setOver(null);
      const slot = document.querySelector(`[data-tray="${k.id}"]`)?.getBoundingClientRect();
      const done = () => {
        setFloat(null);
        setHold(null);
      };
      if (!slot) return done();
      animate(fx, slot.left, home);
      animate(fy, slot.top, home).then(done);
    };

    const move = (e: PointerEvent) => {
      const k = grab.current;
      if (!k) return;
      k.x = e.clientX;
      k.y = e.clientY;
      if (!k.started && Math.hypot(k.x - k.sx, k.y - k.sy) > 6) start(k);
    };
    const up = () => end(true);
    const cancel = () => end(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") end(false);
    };

    const press = (e: ReactPointerEvent<HTMLElement>, id: string) => {
      if (e.button !== 0 || grab.current) return;
      const r = e.currentTarget.getBoundingClientRect();
      const t = live.current.tried;
      grab.current = {
        id,
        x: e.clientX,
        y: e.clientY,
        sx: e.clientX,
        sy: e.clientY,
        ox: e.clientX - r.left,
        oy: e.clientY - r.top,
        w: r.width,
        h: r.height,
        touch: e.pointerType !== "mouse",
        started: false,
        back: t?.id === id ? t.sat : null,
        rows: [],
        box: null,
        over: null,
        raf: 0,
      };
      window.addEventListener("pointermove", move, { passive: true });
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", cancel);
      window.addEventListener("keydown", esc);
    };
    /** Leaving the page mid-drag: drop the listeners, change nothing. */
    const stop = () => {
      const k = grab.current;
      if (k) cancelAnimationFrame(k.raf);
      grab.current = null;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", esc);
    };
    return { press, measure, stop };
  }, [fx, fy, rise]);
  useEffect(() => drag.stop, [drag]);

  // The sheet can grow under the weeks on a phone; keep the drag's idea of the weeks' box current.
  useEffect(() => {
    const sc = scroller.current;
    if (!sc) return;
    const ro = new ResizeObserver(() => {
      const k = grab.current;
      if (k?.started) k.box = sc.getBoundingClientRect();
    });
    ro.observe(sc);
    return () => ro.disconnect();
  }, []);

  // --- tapping and keys ---------------------------------------------------------------------------------

  const pickUp = useCallback(
    (id: string, viaKey: boolean) => {
      if (justDragged.current) return;
      if (hold?.id === id) return cancelHold();
      const back = tried?.id === id ? tried.sat : null;
      setHold({ id, how: viaKey ? "key" : "tap", back });
      setOver(back);
      setTried(null);
      setFocus(null);
    },
    [hold, tried, cancelHold],
  );

  const putOn = useCallback(
    (sat: Day) => {
      if (!hold) return;
      keyDrop.current = hold.how === "key";
      setTried({ id: hold.id, sat });
      setHold(null);
      setOver(null);
    },
    [hold],
  );

  // Keyboard: holding moves focus onto the weekends; putting it down moves focus to the answer.
  useEffect(() => {
    if (hold?.how !== "key") return;
    const first = live.current.hold?.back ?? [...(live.current.targets ?? [])][0];
    if (first) document.querySelector<HTMLElement>(`[data-drop="${first}"]`)?.focus();
  }, [hold?.how]);
  useEffect(() => {
    if (!tried) return;
    if (keyDrop.current) {
      keyDrop.current = false;
      yesRef.current?.focus({ preventScroll: true });
    }
    // The sheet grows under the weeks on a phone; keep the week that was just tried in sight.
    const row = scroller.current?.querySelector<HTMLElement>(`[data-sat="${tried.sat}"]`);
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    requestAnimationFrame(() => row?.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" }));
  }, [tried]);
  useEffect(() => {
    if (!hold || hold.how === "drag") return;
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const id = live.current.hold?.id;
      cancelHold();
      if (id) document.querySelector<HTMLElement>(`[data-tray="${id}"]`)?.focus();
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [hold, cancelHold]);

  // Tell the app what is on show, once the block has been put down.
  const told = useRef<Verdict | null>(null);
  useEffect(() => {
    const v = hold ? null : verdict;
    if (v === told.current) return;
    told.current = v;
    onVerdict?.(v);
  }, [verdict, hold, onVerdict]);

  // --- answers ------------------------------------------------------------------------------------------

  const yes = () => {
    if (!verdict) return;
    onItems(accept(items, verdict), `${verdict.trying.title} is on.`);
    if (proposed) onProposal?.(true);
    setTried(null);
  };
  const no = () => {
    if (proposed) onProposal?.(false);
    setTried(null);
  };
  const onPiece = (p: Piece, viaKey: boolean) => {
    if (p.item.id === tryingId) return pickUp(p.item.id, viaKey);
    if (p.item.id === proposal?.id) return;
    setFocus(p.item.id);
  };

  const held = hold ? byId.get(hold.id) : undefined;
  const docked = over != null;
  const prompt =
    hold && hold.how !== "drag"
      ? hold.how === "key"
        ? "Arrow keys pick a weekend. Enter puts it there."
        : "Tap a weekend."
      : tray.length === 1 && tray[0]
        ? `Put ${tray[0].title} on a weekend.`
        : tray.length
          ? "Put one on a weekend."
          : "Tap a block to see what it’s for.";

  let sheet: ReactNode;
  if (cover) sheet = cover;
  else if (focus && byId.has(focus))
    sheet = (
      <Want items={items} id={focus} hue={hue} onItems={onItems} onClose={() => setFocus(null)} extra={wantExtra} />
    );
  else if (verdict)
    sheet = (
      <TrySheet verdict={verdict} hue={hue} live={hold != null} onYes={yes} onNo={no} yesRef={yesRef}>
        {hold ? null : tryExtra?.(verdict)}
      </TrySheet>
    );
  else if (panel && !hold) sheet = panel;
  else
    sheet = (
      <Sheet>
        <div className="ws-say">{hold && hold.how !== "drag" ? prompt : (promptOver ?? prompt)}</div>
        {tray.length > 0 && (
          <div className="ws-tray">
            {tray.map((t) => {
              const carried = hold?.id === t.id && hold.how === "drag";
              return (
                <Block
                  key={t.id}
                  hue={hue(t.id)}
                  look={carried ? "held" : "solid"}
                  data-tray={t.id}
                  pressed={hold?.id === t.id && !carried}
                  aria-label={`${t.title}. Drag it to a weekend, or tap it and then a weekend.`}
                  onPointerDown={(e) => drag.press(e, t.id)}
                  onClick={(e) => pickUp(t.id, e.detail === 0)}
                >
                  {t.title}
                </Block>
              );
            })}
          </div>
        )}
        {undated.length > 0 && !hold && (
          <div className="ws-undated">
            <p className="try-quiet">No day yet, so I can’t show what these take:</p>
            <div className="j-row">
              {undated.map((u) => (
                <Chip key={u.id} onClick={() => setFocus(u.id)}>
                  {u.title}
                </Chip>
              ))}
            </div>
          </div>
        )}
      </Sheet>
    );

  return (
    <div className="ws" data-holding={hold ? hold.how : undefined} data-picking={onDay ? true : undefined}>
      {top && <header className="ws-top">{top}</header>}
      <motion.div className="ws-scroll" ref={scroller} layoutScroll>
        <Weeks
          rows={weekRows}
          hue={hue}
          moved={moved}
          leaning={leaning}
          closed={closed}
          only={focus ? (byId.get(focus)?.of ?? focus) : null}
          tryingId={tryingId}
          targets={hold && hold.how !== "drag" ? (targets ?? undefined) : undefined}
          over={over}
          heldTitle={held?.title}
          onDay={hold || verdict ? null : onDay}
          fresh={fresh}
          landing={landing}
          onPiece={onPiece}
          onPress={(e, p) => drag.press(e, p.item.id)}
          onWeekend={putOn}
          onOver={setOver}
          onCancel={cancelHold}
        />
      </motion.div>
      <motion.aside className="ws-sheet" layoutScroll aria-label={verdict ? "What it takes" : "Say and do"}>
        {sheet}
        {foot}
      </motion.aside>
      {float && held && (
        <motion.div
          className="ws-float"
          style={{ x: fx, y: fy, width: float.w, height: float.h }}
          initial={{ scale: 1, opacity: 1 }}
          animate={{ opacity: docked ? 0 : 1, scale: docked ? 0.6 : 1.06, rotate: docked ? 0 : -2 }}
          transition={docked ? { ...pop, opacity: { duration: 0.08 } } : pop}
          aria-hidden="true"
        >
          <div className={blockClass({ hue: hue(held.id) })}>{held.title}</div>
        </motion.div>
      )}
      <span className="j-hidden" aria-live="polite">
        {verdict?.headline ?? ""}
      </span>
    </div>
  );
}
