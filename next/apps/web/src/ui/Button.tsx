import type { ComponentPropsWithRef } from "react";
import "./ui.css";

export interface ButtonProps extends ComponentPropsWithRef<"button"> {
  /** solid: the one main action; plain: the other choice; quiet: an underlined word. */
  look?: "solid" | "plain" | "quiet";
  /** Takes the rest of the row. */
  wide?: boolean;
}

export function Button({ look = "plain", wide, className, type = "button", ...rest }: ButtonProps) {
  const cls = ["j-button", look !== "plain" && `j-button--${look}`, wide && "j-button--wide", className]
    .filter(Boolean)
    .join(" ");
  return <button type={type} className={cls} {...rest} />;
}
