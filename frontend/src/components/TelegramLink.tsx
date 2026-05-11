import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import api from "../api/client";

interface TelegramSettingsData {
  telegram_chat_id: string | null;
  telegram_linked: boolean;
}

async function fetchSettings(): Promise<TelegramSettingsData> {
  const res = await api.get("/settings");
  return res.data;
}

async function requestLink(): Promise<{ deep_link: string }> {
  const res = await api.post("/settings/telegram/link");
  return res.data;
}

async function requestUnlink(): Promise<void> {
  await api.post("/settings/telegram/unlink");
}

export function TelegramLink() {
  const queryClient = useQueryClient();

  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: fetchSettings,
    refetchInterval: 3000,
  });

  const linkMut = useMutation({
    mutationFn: requestLink,
    onSuccess: (data) => {
      window.open(data.deep_link, "_blank");
    },
    onError: () => {
      alert("Telegram not configured on the server. Set TELEGRAM_BOT_TOKEN in .env");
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
          <span className="text-xs text-green-600 font-medium">
            Connected
          </span>
          <button
            onClick={() => unlinkMut.mutate()}
            disabled={unlinkMut.isPending}
            className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
          >
            Unlink
          </button>
        </div>
      ) : (
        <button
          onClick={() => linkMut.mutate()}
          disabled={linkMut.isPending}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
        >
          {linkMut.isPending ? "Opening..." : "Link Telegram"}
        </button>
      )}
    </section>
  );
}
