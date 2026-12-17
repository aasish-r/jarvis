// A block flying from the words in the say box to its day in the weeks. It is drawn above everything, so it
// is seen crossing the sheet; the real block stays hidden until it lands.
import type { Hue } from "days";
import { motion } from "motion/react";
import { useLayoutEffect, useState } from "react";
import { blockClass } from "../ui/Block.tsx";

export interface FlightPlan {
  /** The piece key it lands on (the block's `data-piece`). */
  key: string;
  from: DOMRect;
  title: string;
  hue?: Hue;
}

export function Flight({ plan, onDone }: { plan: FlightPlan; onDone: (key: string) => void }) {
  const [to, setTo] = useState<DOMRect | null>(null);
  useLayoutEffect(() => {
    // Two frames: one for the weeks to draw the new block, one for any scroll to settle.
    let raf = requestAnimationFrame(() => {
      raf = requestAnimationFrame(() => {
        const el = document.querySelector<HTMLElement>(`[data-piece="${CSS.escape(plan.key)}"]`);
        if (!el) return onDone(plan.key);
        el.scrollIntoView({ block: "nearest" });
        setTo(el.getBoundingClientRect());
      });
    });
    return () => cancelAnimationFrame(raf);
  }, [plan, onDone]);
  const f = plan.from;
  return (
    <motion.div
      className={blockClass({ hue: plan.hue, size: "s" }, "flight")}
      style={{ left: f.left, top: f.top, width: f.width, height: f.height }}
      initial={{ x: 0, y: 0, scale: 1 }}
      animate={
        to
          ? { x: to.left - f.left, y: to.top - f.top, width: to.width, height: to.height, scale: [1.08, 1] }
          : { scale: 1.08 }
      }
      transition={{ type: "spring", stiffness: 260, damping: 28, mass: 0.9 }}
      onAnimationComplete={() => to && onDone(plan.key)}
      aria-hidden="true"
    >
      <span className="j-block__label">{plan.title}</span>
    </motion.div>
  );
}
