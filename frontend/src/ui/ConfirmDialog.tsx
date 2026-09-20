import { useCallback, useState, type ReactNode } from "react";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Text } from "./Text";
import {
  ConfirmContext,
  type ConfirmFn,
  type ConfirmOptions,
} from "./useConfirm";

interface PendingConfirm extends ConfirmOptions {
  resolve: (confirmed: boolean) => void;
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<PendingConfirm | null>(null);

  const confirm = useCallback<ConfirmFn>(
    (options) =>
      new Promise<boolean>((resolve) => {
        setPending({ ...options, resolve });
      }),
    [],
  );

  function settle(confirmed: boolean) {
    pending?.resolve(confirmed);
    setPending(null);
  }

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      <Modal
        open={pending !== null}
        onClose={() => settle(false)}
        title={pending?.title}
        size="sm"
        ariaLabel={pending?.title}
        footer={
          pending ? (
            <>
              <Button variant="ghost" onClick={() => settle(false)}>
                {pending.cancelLabel ?? "Cancel"}
              </Button>
              <Button
                variant={pending.tone === "danger" ? "danger" : "primary"}
                onClick={() => settle(true)}
              >
                {pending.confirmLabel ?? "Confirm"}
              </Button>
            </>
          ) : null
        }
      >
        {typeof pending?.message === "string" ? (
          <Text variant="body">{pending.message}</Text>
        ) : (
          pending?.message
        )}
      </Modal>
    </ConfirmContext.Provider>
  );
}
