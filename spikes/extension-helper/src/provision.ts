import { getConfig, putWrapped } from "./config";
import { b64uDecode, getKek, wrapDek } from "./keys";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

$<HTMLFormElement>("f").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const msg = $("msg");
  const cfg = await getConfig();
  if (!cfg) {
    msg.textContent = "Save the options first.";
    return;
  }
  const category = $<HTMLSelectElement>("category").value; // `finance` is deliberately not offered
  const input = $<HTMLInputElement>("dek");
  try {
    const kek = (await getKek(true))!;
    const w = await wrapDek(kek, cfg.userId, category, b64uDecode(input.value.trim()));
    await putWrapped(category, w);
    msg.textContent = `Stored a wrapped ${category} key.`;
  } catch (e) {
    msg.textContent = `Failed: ${(e as Error).message}`;
  } finally {
    input.value = "";
  }
});
