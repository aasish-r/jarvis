import { useState } from "react";
import { enrollChannel, getVapidPublicKey } from "../api/notifications";

export type WebPushStatus =
  | "idle"
  | "requesting"
  | "granted"
  | "denied"
  | "error";

function base64UrlToUint8Array(value: string): Uint8Array {
  const padded = value + "=".repeat((4 - (value.length % 4)) % 4);
  const base64 = padded.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const bytes = new Uint8Array(raw.length);
  for (let index = 0; index < raw.length; index += 1) {
    bytes[index] = raw.charCodeAt(index);
  }
  return bytes;
}

export function useWebPush() {
  const [status, setStatus] = useState<WebPushStatus>("idle");

  async function enable(): Promise<void> {
    if (
      !("serviceWorker" in navigator) ||
      typeof Notification === "undefined"
    ) {
      setStatus("error");
      return;
    }

    setStatus("requesting");
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setStatus("denied");
        return;
      }

      const { public_key: publicKey } = await getVapidPublicKey();
      const registration = await navigator.serviceWorker.ready;
      const existingSubscription =
        await registration.pushManager.getSubscription();
      await existingSubscription?.unsubscribe();
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64UrlToUint8Array(publicKey) as BufferSource,
      });

      await enrollChannel({
        kind: "web_push",
        token: JSON.stringify(subscription.toJSON()),
        platform: navigator.userAgent.includes("Mac")
          ? "chrome-mac"
          : navigator.platform,
      });
      setStatus("granted");
    } catch {
      setStatus("error");
    }
  }

  return { status, enable };
}
