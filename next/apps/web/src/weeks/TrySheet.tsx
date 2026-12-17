// What one yes takes: the headline, the pieces that lose their place, and money only when money decides.
import type { Day, Hue, Item, Money, Verdict } from "days";
import { motion } from "motion/react";
import { type ReactNode, type Ref, useId, useState } from "react";
import { blockClass } from "../ui/Block.tsx";
import { Button } from "../ui/Button.tsx";
import { hueClass } from "../ui/hue.ts";
import { Sheet } from "../ui/Sheet.tsx";
import { glide } from "./Weeks.tsx";
import { cash, moneyDetail, moneyLine, short, yesWords } from "./words.ts";

export interface TrySheetProps {
  verdict: Verdict;
  /** The colour of a want, by its id. */
  hue: (want: string) => Hue;
  /** Still being carried: show what it takes, but no buttons yet. */
  live?: boolean;
  /** Today, so a price paid now can say so under a later trip. */
  today?: Day;
  onYes?: () => void;
  onNo?: () => void;
  /** Change or remove the thing being tried, instead of answering. */
  onChange?: () => void;
  /** Focus lands here after a keyboard drop. */
  yesRef?: Ref<HTMLButtonElement>;
  /** Under the money line: asking for a missing figure. */
  children?: ReactNode;
}

export function TrySheet({ verdict: v, hue, live, today, onYes, onNo, onChange, yesRef, children }: TrySheetProps) {
  const [open, setOpen] = useState(false);
  const barId = useId();
  // A price with no day: the headline already is what the money says.
  const bare = v.trying.when == null;
  const said = moneyLine(v.money);
  // A trip paid for today in another month's weeks: say when the money goes, so the month makes sense.
  const paidNow =
    v.pays &&
    v.pays === today &&
    v.pays.slice(0, 7) !== (v.weeks.pieces.find((p) => p.item.id === v.trying.id)?.from ?? v.pays).slice(0, 7);
  const line = bare ? (said ? "How it adds up" : null) : said && paidNow ? `Paid today. ${said}` : said;
  const hasDetail = v.money != null && moneyDetail(v.money) != null;

  return (
    <Sheet
      title={v.headline}
      actions={
        live ? undefined : (
          <>
            <Button look="solid" wide onClick={onYes} ref={yesRef}>
              {yesWords(v)}
            </Button>
            <Button onClick={onNo}>No</Button>
          </>
        )
      }
    >
      {v.lost.length > 0 && (
        <div className="try-lost">
          {v.lost.map((p) => (
            <motion.div
              key={p.key}
              layoutId={p.key}
              transition={{ layout: glide }}
              className={blockClass({ hue: hue(p.want), look: "lost", size: "s" })}
              aria-label={`${p.item.title} on ${short(p.was)} loses its place`}
            >
              <span className="j-block__label">{p.item.title}</span>
              {p.item.hours ? <span className="j-block__aside">{p.item.hours} h</span> : null}
            </motion.div>
          ))}
        </div>
      )}
      {v.squeezed?.map((s) => (
        <p key={`${s.item.id}@${s.week}`} className="try-quiet">
          {`Week of ${short(s.week)} has room for ${s.room === 0 ? "no" : s.room} ${s.item.title.toLowerCase()}${s.room === 1 ? "" : "s"}.`}
        </p>
      ))}
      {line &&
        (hasDetail ? (
          <Button
            look="quiet"
            className="try-money"
            aria-expanded={open}
            aria-controls={barId}
            onClick={() => setOpen((o) => !o)}
          >
            {line}
          </Button>
        ) : bare ? null : (
          <p className="try-quiet">{line}</p>
        ))}
      {open && v.money && (
        <div id={barId}>
          <MoneyBar money={v.money} title={v.trying.title} amount={v.trying.amount} hue={hue(v.trying.id)} />
        </div>
      )}
      {children}
      {onChange && !live && (
        <Button look="quiet" className="try-change" onClick={onChange}>
          Change or remove
        </Button>
      )}
    </Sheet>
  );
}

/** What the yes takes, what is left, and what is usually needed, on one line of colour. */
export function MoneyBar({
  money: m,
  title,
  amount,
  hue,
}: {
  money: Money;
  title: string;
  amount: Item["amount"];
  hue: Hue;
}) {
  const detail = moneyDetail(m);
  if (m.kind === "unseen" || m.kind === "short" || typeof amount !== "number")
    return detail ? <p className="try-quiet">{detail}</p> : null;
  const takes = Math.abs(amount);
  const left = Math.max(0, m.left);
  const usual = "usual" in m ? m.usual : null;
  const max = Math.max(takes + left, usual ? takes + usual[1] : 0) || 1;
  const pc = (n: number) => `${(n / max) * 100}%`;
  return (
    <div className="bar">
      <div className="bar-track" role="img" aria-label={`${title} takes ${cash(takes)}. ${cash(left)} left.`}>
        <span className={`bar-seg ${hueClass(hue)}`} style={{ width: pc(takes), background: "var(--hue)" }}>
          {title}
        </span>
        <span className="bar-seg bar-left" style={{ width: pc(left) }}>
          Left
        </span>
      </div>
      {usual && (
        <div className="bar-usual" aria-hidden="true">
          <span style={{ left: pc(takes), width: pc(usual[0]) }} />
          <span style={{ left: pc(takes + usual[0]), width: pc(usual[1] - usual[0]) }} />
          <i style={{ left: pc(takes) }}>usually needed</i>
        </div>
      )}
      {detail && <p className="try-quiet">{detail}</p>}
    </div>
  );
}
