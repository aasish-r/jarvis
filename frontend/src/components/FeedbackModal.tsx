import { useRef, useState } from "react";
import { Button, Modal } from "../ui";

interface Props {
  onSubmit: (reason: string) => void;
  onSkip: () => void;
}

/**
 * Feedback modal for reject-reason capture.
 * Expects to be mounted only when visible (use conditional rendering in parent).
 * State resets naturally on mount/unmount.
 */
export function FeedbackModal({ onSubmit, onSkip }: Props) {
  const [reason, setReason] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  return (
    <Modal
      open
      onClose={onSkip}
      title="Why did you reject this?"
      size="sm"
      showClose={false}
      closeOnBackdrop={false}
      initialFocusRef={textareaRef}
      footer={
        <>
          <Button variant="ghost" onClick={onSkip}>
            Skip
          </Button>
          <Button
            variant="gold"
            disabled={reason.trim().length === 0}
            onClick={() => onSubmit(reason)}
          >
            Send Feedback
          </Button>
        </>
      }
    >
      <p className="text-label text-text-muted">
        Optional -- helps Jarvis learn
      </p>
      <textarea
        ref={textareaRef}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        className="mt-3 h-20 w-full resize-none rounded-md border border-border-default p-2 text-label font-normal focus:outline-none focus:ring-2 focus:ring-accent-gold focus:ring-offset-2"
        placeholder="e.g. I prefer deep work in the afternoon"
      />
    </Modal>
  );
}
