import { Button, Text } from "../ui";

interface WellbeingPairingCodeProps {
  code: string;
  expiresAt: string | null;
  onHide: () => void;
}

/**
 * The one-time pairing-code display shared by the two Wellbeing pairing cards
 * (#202): the code in mono, its expiry, and the quiet hide control.
 */
export function WellbeingPairingCode({
  code,
  expiresAt,
  onHide,
}: WellbeingPairingCodeProps) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-md bg-bg-chip px-3 py-2.5">
      <div>
        <Text as="p" variant="body-strong" className="font-mono tracking-wider">
          {code}
        </Text>
        {expiresAt ? (
          <Text as="p" variant="label" className="mt-0.5">
            Expires {new Date(expiresAt).toLocaleTimeString()}
          </Text>
        ) : null}
      </div>
      <Button variant="ghost" size="sm" onClick={onHide}>
        Hide
      </Button>
    </div>
  );
}
