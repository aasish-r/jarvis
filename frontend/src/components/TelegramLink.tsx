import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import api from "../api/client";

interface TelegramSettingsData {
  telegram_chat_id: string | null;
  telegram_linked: boolean;
}

interface LinkPayload {
  deep_link: string;
  token: string;
}

async function fetchSettings(): Promise<TelegramSettingsData> {
  const res = await api.get("/settings");
  return res.data;
}

async function requestLink(): Promise<LinkPayload> {
  const res = await api.post("/settings/telegram/link");
  return res.data;
}

async function requestUnlink(): Promise<void> {
  await api.post("/settings/telegram/unlink");
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={async () => {
        await navigator.clipboard.writeText(value);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
      className="px-2 py-1 border border-border-default text-text-muted text-[10px] rounded hover:bg-bg-chip"
    >
      {copied ? "Copied" : label}
    </button>
  );
}

export function TelegramLink() {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<LinkPayload | null>(null);

  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: fetchSettings,
    refetchInterval: 3000,
  });

  const linkMut = useMutation({
    mutationFn: requestLink,
    onSuccess: (data) => {
      setPending(data);
    },
    onError: () => {
      alert(
        "Telegram not configured on the server. Set TELEGRAM_BOT_TOKEN in .env",
      );
    },
  });

  const unlinkMut = useMutation({
    mutationFn: requestUnlink,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  if (isLoading) return <div className="text-text-muted">Loading...</div>;

  const linked = settings?.telegram_linked;
  const showPending = !linked && pending !== null;

  return (
    <section className="border border-border-subtle rounded-lg p-5">
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Telegram
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        Link your Telegram account to capture logs on the go and receive
        notifications.
      </p>

      {linked ? (
        <div className="flex items-center gap-3">
          <span className="text-xs text-green-600 font-medium">Connected</span>
          <button
            onClick={() => unlinkMut.mutate()}
            disabled={unlinkMut.isPending}
            className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
          >
            Unlink
          </button>
        </div>
      ) : showPending && pending ? (
        <div className="flex flex-col gap-4">
          <div className="flex gap-4 items-start">
            <div className="bg-white p-2 rounded">
              <QRCodeSVG value={pending.deep_link} size={140} level="M" />
            </div>
            <div className="flex-1 text-xs text-text-secondary space-y-2">
              <p>
                Scan the QR with your phone, or open the link below in any
                Telegram client and tap <span className="font-mono">Start</span>
                .
              </p>
              <p className="text-text-muted">
                Code expires in ~10 min. This panel closes automatically once
                linked.
              </p>
            </div>
          </div>

          <div className="flex flex-col gap-2 text-xs">
            <div className="flex items-center gap-2">
              <code className="flex-1 truncate font-mono text-text-secondary bg-bg-chip px-2 py-1 rounded">
                {pending.deep_link}
              </code>
              <CopyButton value={pending.deep_link} label="Copy link" />
            </div>
            <div className="flex items-center gap-2">
              <code className="flex-1 truncate font-mono text-text-secondary bg-bg-chip px-2 py-1 rounded">
                /start {pending.token}
              </code>
              <CopyButton
                value={`/start ${pending.token}`}
                label="Copy command"
              />
            </div>
          </div>

          <div>
            <button
              onClick={() => setPending(null)}
              className="text-[11px] text-text-muted hover:text-text-secondary"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          onClick={() => linkMut.mutate()}
          disabled={linkMut.isPending}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
        >
          {linkMut.isPending ? "Generating..." : "Link Telegram"}
        </button>
      )}
    </section>
  );
}
