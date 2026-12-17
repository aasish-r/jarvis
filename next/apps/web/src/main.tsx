import "./styles/index.css";
import { today as todayOf } from "days";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { linkToCode } from "vault";
import { App, type Boot } from "./app/App.tsx";
import { finish } from "./google/auth.ts";

// Before anything else reads the address: a return from Google carries a key in the fragment, and a link can
// carry a keep code or an invite. All three are taken out of the address and its history at once.
const google = finish();
const hash = location.hash.slice(1);
const fragment = new URLSearchParams(hash);
// A damaged keep link is still a keep link: it is passed on as it is, so the page can say why it won't open.
const keepCode = hash ? (linkToCode(location.href) ?? (fragment.get("keep")?.trim().slice(0, 120) || null)) : null;
const invite = fragment.get("code")?.trim().slice(0, 120) || null;
if (hash) history.replaceState(null, "", `${location.pathname}${location.search}`);

// `?theme=dark|light` pins a theme and `?today=YYYY-MM-DD` pins the day, so pictures of the page can be compared.
const params = new URLSearchParams(location.search);
const theme = params.get("theme");
if (theme === "dark" || theme === "light") document.documentElement.dataset.theme = theme;
const pinned = params.get("today");
const today = pinned && /^\d{4}-\d{2}-\d{2}$/.test(pinned) ? pinned : todayOf();
const shared = params.has("shared");
if (shared) history.replaceState(null, "", location.pathname);

const boot: Boot = { today, google, keepCode, invite, shared };

// The service worker opens the app offline and receives shares. Trusted Types guard the script address.
if ("serviceWorker" in navigator && import.meta.env.PROD) {
  const tt = (
    window as { trustedTypes?: { createPolicy: (n: string, p: object) => { createScriptURL(s: string): string } } }
  ).trustedTypes;
  const url = tt
    ? tt.createPolicy("sw", { createScriptURL: (s: string) => (s === "/sw.js" ? s : "") }).createScriptURL("/sw.js")
    : "/sw.js";
  navigator.serviceWorker.register(url as string, { scope: "/" }).catch(() => {});
}

const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <StrictMode>
      <App boot={boot} />
    </StrictMode>,
  );
