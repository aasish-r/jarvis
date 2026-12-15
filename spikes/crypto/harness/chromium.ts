// Serves the bundled lib on http://127.0.0.1 (a secure context) and drives it in
// Playwright's Chromium. Also tries the system Chrome channel if one is installed.
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { type Browser, type Page, chromium } from 'playwright';
import { bundleForBrowser } from './bundle.ts';

export interface ChromiumSession { label: string; version: string; page: Page; stop: () => Promise<void> }

export async function startServer(): Promise<{ url: string; close: () => Promise<void> }> {
  const js = await bundleForBrowser();
  const srv = createServer((req, res) => {
    if (req.url === '/t3.js') { res.writeHead(200, { 'content-type': 'text/javascript' }); res.end(js); return; }
    res.writeHead(200, { 'content-type': 'text/html' });
    res.end('<!doctype html><meta charset="utf-8"><title>t3</title><script src="/t3.js"></script>');
  });
  await new Promise<void>((r) => srv.listen(0, '127.0.0.1', r));
  return { url: `http://127.0.0.1:${(srv.address() as AddressInfo).port}/`, close: () => new Promise((r) => srv.close(() => r())) };
}

export const CHANNELS: Array<{ label: string; channel?: string }> = [
  { label: 'playwright-chromium', channel: 'chromium' },
  { label: 'system-chrome', channel: 'chrome' },
];

export async function openChromium(url: string, channel?: string): Promise<{ browser: Browser; page: Page } | null> {
  let browser: Browser;
  try { browser = await chromium.launch(channel ? { channel } : {}); } catch { return null; }
  const page = await browser.newPage();
  await page.goto(url);
  await page.waitForFunction(() => typeof (globalThis as { T3?: unknown }).T3 === 'object');
  return { browser, page };
}
