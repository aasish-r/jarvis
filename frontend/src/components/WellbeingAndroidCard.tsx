import { Button, Card, Heading, Text } from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";

/**
 * One concern of the Wellbeing settings (#202): pairing the native Android
 * app. The legacy Automate flow stays available once a code is showing.
 */
export function WellbeingAndroidCard() {
  const {
    androidCode,
    androidExpiresAt,
    requestAndroidCode,
    isGeneratingAndroidCode,
    clearAndroidCode,
  } = useWellbeingPanel();

  return (
    <Card as="section" padding="lg" aria-labelledby="wellbeing-android-heading">
      <Heading id="wellbeing-android-heading" variant="section">
        Android phone
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        Connect your Android phone with the native Jarvis app to track time
        spent in apps. Grant Usage Access before syncing. Pairing codes are
        one-time and expire in 10 minutes.
      </Text>

      <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md bg-bg-chip px-3 py-2">
        <Text as="span" variant="label">
          Native app setup:
        </Text>
        <a
          href="/static/mobile/android-wellbeing-app/README.md"
          className="text-label text-text-primary underline hover:text-text-secondary"
        >
          android-wellbeing-app README
        </a>
      </div>

      {androidCode ? (
        <div className="mt-4 space-y-3">
          <div className="flex items-center justify-between gap-3 rounded-md bg-bg-chip px-3 py-2.5">
            <div>
              <Text
                as="p"
                variant="body-strong"
                className="font-mono tracking-wider"
              >
                {androidCode}
              </Text>
              {androidExpiresAt ? (
                <Text as="p" variant="label" className="mt-0.5">
                  Expires {new Date(androidExpiresAt).toLocaleTimeString()}
                </Text>
              ) : null}
            </div>
            <Button variant="ghost" size="sm" onClick={clearAndroidCode}>
              Hide
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-2 rounded-md bg-bg-chip px-3 py-2">
            <Text as="span" variant="label">
              Legacy Automate flow:
            </Text>
            <a
              href="/static/mobile/jarvis-android-wellbeing.flo"
              download
              className="text-label text-text-primary underline hover:text-text-secondary"
            >
              jarvis-android-wellbeing.flo
            </a>
          </div>
        </div>
      ) : (
        <Button
          className="mt-4"
          loading={isGeneratingAndroidCode}
          onClick={() => {
            requestAndroidCode();
          }}
        >
          Generate pairing code
        </Button>
      )}
    </Card>
  );
}
