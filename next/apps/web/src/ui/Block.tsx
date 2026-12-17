import type { Hue } from "days";
import type { HTMLAttributes, MouseEvent, ReactNode } from "react";
import { hueClass } from "./hue.ts";
import "./ui.css";

export type BlockLook = "solid" | "lost" | "unknown" | "held";

export interface BlockOptions {
  hue?: Hue;
  /** solid: spoken for. lost: had a place and this yes takes it (dashed). unknown: nothing I know of (dotted). held: the empty spot of a block being carried. */
  look?: BlockLook;
  size?: "s" | "m" | "l";
}

/** The class list for a block, for callers that render their own element (a motion element, say). */
export function blockClass({ hue, look = "solid", size = "m" }: BlockOptions, extra?: string): string {
  return ["j-block", size !== "m" && `j-block--${size}`, look !== "solid" && `j-block--${look}`, hueClass(hue), extra]
    .filter(Boolean)
    .join(" ");
}

export interface BlockProps extends BlockOptions, Omit<HTMLAttributes<HTMLElement>, "children" | "onClick"> {
  children?: ReactNode;
  /** Shown at the far end, lighter: "5 h", "16 Jan". */
  aside?: ReactNode;
  /** Makes it a button. */
  onClick?: (e: MouseEvent<HTMLButtonElement>) => void;
  pressed?: boolean;
}

export function Block({ hue, look, size, aside, children, className, onClick, pressed, ...rest }: BlockProps) {
  const cls = blockClass({ hue, look, size }, className);
  const inner = (
    <>
      <span className="j-block__label">{children}</span>
      {aside != null && <span className="j-block__aside">{aside}</span>}
    </>
  );
  if (onClick)
    return (
      <button type="button" className={cls} onClick={onClick} aria-pressed={pressed} {...rest}>
        {inner}
      </button>
    );
  return (
    <div className={cls} {...rest}>
      {inner}
    </div>
  );
}
