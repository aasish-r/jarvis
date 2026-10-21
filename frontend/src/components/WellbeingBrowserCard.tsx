import { Button, Card, Heading, Text } from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";
import { WellbeingPairingCode } from "./WellbeingPairingCode";

/**
 * One concern of the Wellbeing settings (#202): pairing the Chrome extension.
 * A pairing code is one-time and expires in 10 minutes.
 */
export function WellbeingBrowserCard() {
  const {
    linkCode,
    linkExpiresAt,
    requestLinkCode,
    isGeneratingLinkCode,
    clearLinkCode,
  } = useWellbeingPanel();

  return (
    <Card as="section" padding="lg" aria-labelledby="wellbeing-browser-heading">
      <Heading id="wellbeing-browser-heading" variant="section">
        Browser extension
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        Connect the Chrome extension so Jarvis can track time on attention-risk
        sites. Pairing codes are one-time and expire in 10 minutes.
      </Text>

      {linkCode ? (
        <div className="mt-4">
          <WellbeingPairingCode
            code={linkCode}
            expiresAt={linkExpiresAt}
            onHide={clearLinkCode}
          />
        </div>
      ) : (
        <Button
          className="mt-4"
          loading={isGeneratingLinkCode}
          onClick={() => {
            requestLinkCode();
          }}
        >
          Generate pairing code
        </Button>
      )}
    </Card>
  );
}
