import { ExternalLink, Text } from "../../ui";
import type { FinanceEvidence } from "../../types/finance";

const EVIDENCE_KIND: Record<FinanceEvidence["kind"], string> = {
  bank_alert: "Bank alert",
  card_alert: "Card alert",
  merchant_receipt: "Receipt",
  investment: "Investment",
  statement: "Statement",
  other: "Other",
};

/** "16 Nov, 9:01 am" in the owner's locale. */
function formatReceived(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

/**
 * The emails behind a row — header, kind, sender, when, the parsed summary and
 * "Open in Gmail" — never the body. Shared by the Money drawer and the
 * Conversation's Money review Pane so both show the same evidence.
 */
export function EvidenceItems({ items }: { items: FinanceEvidence[] }) {
  return (
    <ul className="space-y-3">
      {items.map((item) => (
        <li key={item.id}>
          <Text variant="body" className="block">
            {item.subject ?? "(no subject)"}
          </Text>
          <Text variant="muted" className="block">
            {[
              EVIDENCE_KIND[item.kind] ?? item.kind,
              item.sender,
              item.received_at ? formatReceived(item.received_at) : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </Text>
          {item.summary ? (
            <Text variant="dim" className="block">
              {item.summary}
            </Text>
          ) : null}
          {item.url ? (
            <ExternalLink href={item.url}>Open in Gmail</ExternalLink>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
