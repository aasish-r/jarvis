// Starts `wrangler dev` (local workerd) for harness/worker.ts and returns its URL.
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));

function freePort(): Promise<number> {
  return new Promise((res, rej) => {
    const s = createServer();
    s.listen(0, '127.0.0.1', () => { const p = (s.address() as { port: number }).port; s.close(() => res(p)); });
    s.on('error', rej);
  });
}

export async function startWorkerd(): Promise<{ url: string; workerdVersion: string; stop: () => Promise<void> }> {
  const [port, inspector] = [await freePort(), await freePort()];
  const bin = fileURLToPath(new URL('../../node_modules/.bin/wrangler', import.meta.url));
  const child = spawn(bin, ['dev', '--port', String(port), '--inspector-port', String(inspector), '--ip', '127.0.0.1', '--log-level', 'warn'], {
    cwd: root, env: { ...process.env, WRANGLER_SEND_METRICS: 'false', CI: '1' }, stdio: ['ignore', 'pipe', 'pipe'],
  });
  let errOut = '';
  child.stderr.on('data', (d) => { errOut += d; });
  child.stdout.on('data', () => {});
  const url = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 120; i++) {
    if (child.exitCode !== null) throw new Error('wrangler dev exited: ' + errOut.slice(-2000));
    try { const r = await fetch(url + '/ping'); if (r.status === 404) break; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  const { execFileSync } = await import('node:child_process');
  const { createRequire } = await import('node:module');
  let workerdVersion = 'unknown';
  try {
    const req = createRequire(createRequire(import.meta.url).resolve('wrangler/package.json'));
    const wbin = req.resolve('workerd/package.json').replace(/package\.json$/, 'bin/workerd');
    workerdVersion = execFileSync(wbin, ['--version']).toString().trim();
  } catch { /* other platform */ }
  return {
    url, workerdVersion,
    stop: () => new Promise((res) => { child.once('exit', () => res()); child.kill('SIGTERM'); setTimeout(() => { child.kill('SIGKILL'); res(); }, 5000); }),
  };
}
