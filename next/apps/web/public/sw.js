// Opens the app offline, and takes things shared into it from other apps. A share is handled here and only
// here: the text or file goes into this device's own database and the app picks it up. It is never sent to
// the network and never put in an address.
const CACHE = "jarvis-shell-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname === "/share") {
    e.respondWith(share(e.request));
    return;
  }
  // The API and anything that isn't a plain read go straight through, never cached.
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  if (e.request.mode === "navigate") {
    e.respondWith(page(e.request));
    return;
  }
  e.respondWith(asset(e.request));
});

/** The page: fresh when online, the last good copy when not. */
async function page(req) {
  const cache = await caches.open(CACHE);
  try {
    const res = await fetch(req);
    if (res.ok) await cache.put("/", res.clone());
    return res;
  } catch {
    return (await cache.match("/")) ?? Response.error();
  }
}

/** Built scripts, styles and fonts have their content in their names, so a cached copy is always right.
 *  Anything else (the manifest, icons) is fetched fresh, and the cached copy is only for offline. */
async function asset(req) {
  const cache = await caches.open(CACHE);
  const named = new URL(req.url).pathname.startsWith("/assets/");
  const hit = await cache.match(req);
  if (hit && named) return hit;
  try {
    const res = await fetch(req);
    if (res.ok && res.type === "basic") await cache.put(req, res.clone());
    return res;
  } catch {
    return hit ?? Response.error();
  }
}

async function share(req) {
  if (req.method === "POST") {
    try {
      const form = await req.formData();
      const text = ["title", "text", "url"]
        .map((k) => form.get(k))
        .filter((v) => typeof v === "string" && v.trim())
        .join(" ")
        .slice(0, 4000);
      const files = [];
      for (const f of form.getAll("file")) {
        if (typeof f === "string" || f.size > 5_000_000) continue;
        files.push({ name: f.name || "shared", text: await f.text() });
      }
      if (text || files.length) await put("shared", { text, files });
    } catch {
      // Nothing readable was shared: open the app as it is.
    }
  }
  return Response.redirect("/?shared", 303);
}

/** The same database and store the app uses (src/app/db.ts). */
function put(key, value) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("jarvis", 1);
    open.onupgradeneeded = () => {
      if (!open.result.objectStoreNames.contains("kv")) open.result.createObjectStore("kv");
    };
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction("kv", "readwrite");
      tx.objectStore("kv").put(value, key);
      tx.oncomplete = () => {
        db.close();
        resolve();
      };
      tx.onerror = () => reject(tx.error);
    };
  });
}
