// Options page for the Jarvis Wellbeing extension.
//
// Single user-controlled preference: "Capture page titles".
//
// Storage layout: stored under chrome.storage.local key "options" as a plain
// object so future toggles can live alongside it without re-keying:
//
//   { options: { capture_titles: boolean } }
//
// This is a *client-side* override that's belt-and-braces on top of the
// server-driven per-domain `capture_titles` flag. The server filter is the
// authoritative one; this just lets the user pre-strip titles before they
// ever leave the browser.

type OptionsState = {
  capture_titles: boolean;
};

const DEFAULTS: OptionsState = {
  capture_titles: true,
};

const OPTIONS_KEY = "options";

async function loadOptions(): Promise<OptionsState> {
  const result = await chrome.storage.local.get([OPTIONS_KEY]);
  const stored = result[OPTIONS_KEY] as Partial<OptionsState> | undefined;
  return {
    capture_titles:
      typeof stored?.capture_titles === "boolean"
        ? stored.capture_titles
        : DEFAULTS.capture_titles,
  };
}

async function saveOptions(next: OptionsState): Promise<void> {
  await chrome.storage.local.set({ [OPTIONS_KEY]: next });
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Partial<Record<string, string>> = {},
  children: (Node | string)[] = [],
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined) continue;
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (typeof c === "string") node.appendChild(document.createTextNode(c));
    else node.appendChild(c);
  }
  return node;
}

async function render(): Promise<void> {
  const root = document.getElementById("content")!;
  root.innerHTML = "";

  const state = await loadOptions();

  const checkbox = el("input", {
    type: "checkbox",
    id: "capture-titles",
  }) as HTMLInputElement;
  checkbox.checked = state.capture_titles;

  const label = el("label", { for: "capture-titles" }, ["Capture page titles"]);

  const savedHint = el("span", { class: "saved-indicator", id: "saved-hint" }, [
    "Saved",
  ]) as HTMLSpanElement;

  const toggleRow = el("div", { class: "toggle-row" }, [
    checkbox,
    label,
    savedHint,
  ]);

  const explainer = el("p", { class: "explainer" }, [
    "When ON, the extension sends the page title (e.g. browser tab text) along ",
    "with each engagement event for sites you've allowlisted in Jarvis. Turn this ",
    "OFF to strip titles from outgoing events before they leave this browser. ",
    "Note: Jarvis also has a per-domain ",
    el("strong", {}, ["capture_titles"]),
    " toggle on the server, which is the authoritative filter — this option is an ",
    "extra client-side guard.",
  ]);

  checkbox.addEventListener("change", async () => {
    const next: OptionsState = { capture_titles: checkbox.checked };
    await saveOptions(next);
    savedHint.classList.add("visible");
    setTimeout(() => savedHint.classList.remove("visible"), 1500);
  });

  root.appendChild(toggleRow);
  root.appendChild(explainer);
}

void render();
