import { Card, Divider, SectionLabel, Text } from "../../ui";

interface Props {
  testId?: string;
}

/**
 * The quiet capture card for phone-only v1: what the Android app sends and what
 * it does not. It is not a review surface and has no connection controls — the
 * web page cannot pair, inspect or unpair a phone; staged messages simply appear
 * in the Review strip above.
 */
export function CaptureCard({ testId = "finance-capture" }: Props) {
  return (
    <Card data-testid={testId} padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Capture</SectionLabel>
        <Text variant="dim">Phone</Text>
      </div>

      <div className="mt-3 space-y-2">
        <Text variant="body" className="text-text-secondary">
          The Android app captures allowlisted bank and UPI notifications on the
          device and sends only those. The personal build can also read bank SMS
          when you enable it.
        </Text>
        <Text variant="dim" className="block">
          Staged spends wait in the Review strip until you accept or ignore
          them.
        </Text>
      </div>

      <Divider className="my-3" />

      <Text variant="dim" className="block">
        This page can&apos;t see whether your phone is paired.
      </Text>
    </Card>
  );
}
