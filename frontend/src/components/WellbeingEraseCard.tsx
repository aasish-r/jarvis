import { Button, Card, Heading, Modal, Text } from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";

/**
 * One concern of the Wellbeing settings (#202): erasing all tracked
 * attention data. The red-edged card marks it as the destructive action on
 * the page; the wipe itself always passes through the confirmation modal.
 */
export function WellbeingEraseCard() {
  const {
    wipeConfirmOpen,
    openWipeConfirm,
    closeWipeConfirm,
    wipe,
    isWiping,
    wipeError,
    wipeResult,
  } = useWellbeingPanel();

  return (
    <Card
      variant="high"
      as="section"
      padding="lg"
      aria-labelledby="wellbeing-erase-heading"
    >
      <Heading id="wellbeing-erase-heading" variant="section">
        Erase all data
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        Permanently deletes events, rollups, devices, link tokens, and
        tracked-domain settings for your account. This cannot be undone.
      </Text>

      {wipeResult ? (
        <Text variant="muted" as="p" className="mt-3">
          Deleted: {wipeResult.events} events, {wipeResult.rollups} rollups,{" "}
          {wipeResult.tracked_domains} domains, {wipeResult.link_tokens} link
          tokens, {wipeResult.devices} devices.
        </Text>
      ) : null}
      {wipeError ? (
        <Text
          as="p"
          variant="label"
          className="mt-3 text-accent-red"
          role="alert"
        >
          Failed to erase data. Please try again.
        </Text>
      ) : null}

      <Button
        variant="danger"
        size="sm"
        className="mt-3"
        disabled={isWiping}
        onClick={openWipeConfirm}
      >
        Erase all wellbeing data
      </Button>

      {wipeConfirmOpen ? (
        <Modal
          open
          onClose={() => {
            if (!isWiping) closeWipeConfirm();
          }}
          title="Are you absolutely sure?"
          size="sm"
          showClose={false}
          closeOnBackdrop={!isWiping}
          footer={
            <>
              <Button
                variant="ghost"
                disabled={isWiping}
                onClick={closeWipeConfirm}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                loading={isWiping}
                onClick={() => {
                  wipe();
                }}
              >
                Erase
              </Button>
            </>
          }
        >
          <Text variant="muted" as="p">
            This will permanently delete all wellbeing events, rollups, devices,
            link tokens, and tracked-domain settings for your account. This
            cannot be undone.
          </Text>
        </Modal>
      ) : null}
    </Card>
  );
}
