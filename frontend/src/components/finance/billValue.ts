import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceBillValue } from "../../types/finance";

/** "Paid ₹2,500 · Got back ₹3,100 (saved ₹2,000, earned ₹1,100) · Net +₹600 · last used 12 Nov". */
export function valueLine(value: FinanceBillValue): string {
  const parts = [`Paid ${formatInr(value.paid_minor)}`];
  if (value.got_back_minor > 0) {
    parts.push(
      `Got back ${formatInr(value.got_back_minor)} (saved ${formatInr(value.saved_minor)}, earned ${formatInr(value.earned_minor)})`,
    );
    parts.push(
      `Net ${value.net_minor < 0 ? "−" : "+"}${formatInr(Math.abs(value.net_minor))}`,
    );
    if (value.last_used_on)
      parts.push(`last used ${formatShortDate(value.last_used_on)}`);
  }
  return parts.join(" · ");
}
