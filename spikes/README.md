# Phase 0 spikes (issue #623)

**Throwaway code.** Each folder here answers one yes/no question about the privacy rewrite, which moves Jarvis to Cloudflare with device-held keys. The answers go into an ADR in `docs/adr/`. Then this whole folder is deleted (task T11). Do not import anything from here into the app, and do not polish it.

| Folder | Task | Question it answers |
| --- | --- | --- |
| `contracts/` | T1 | Shared formats every spike follows: envelopes, keys, grant API, canaries |
| `worker/` | T2 | Can a per-user Durable Object store only ciphertext and run a job backlog that waits for a device grant? (AC1, AC5) |
| `crypto/`, `android-crypto/` | T3 | Does `MLKEM768-X25519` work in workerd, Chrome and Android 17, and do TS and Kotlin agree byte for byte? (AC3) |
| `prf/` | T4 | Does a passkey's PRF give the same secret on Chrome and the Pixel 7, enough to unwrap the master key with the server blind? (AC2) |
| `pii/` | T5 | Can we keep identifiers out of Claude requests and restore them exactly, including tool arguments and streamed output? (AC6) |
| `android-helper/` | T6 | Does a content-free FCM message wake an idle phone reliably enough to grant keys? (AC4) |
| `extension-helper/` | T7 | Can the Chrome extension act as a helper? (AC5) |
| `e2e/` | T8 | Does it all work deployed, with one real Claude call? (AC5, AC6) |
| `phone-shell/` | T13 | Can a conversation run on the phone (the web app in a native shell, an encrypted local cache, an on-device tool loop) so the server only relays masked text? (AC9) |
| `audit/` | T9 | What design problems in today's code must the rewrite fix? (AC8) |
| `results/` | T10 | Evidence from the owner's devices |

## Rules

- **No real user data, ever.** Use only `contracts/canaries.json` and made-up content.
- **No secrets in git.** Secrets go through `wrangler secret put` or local `.dev.vars` (gitignored).
- **No logging of keys or plaintext.** Not even in a spike. AC6 checks the logs too.
- Each JS/TS spike is an npm workspace (`npm install` at `spikes/`, then `npm test -w <folder>`). Node 24.
- Follow `contracts/` exactly. If a contract is wrong, say so in your task report rather than diverging silently.
- Web code follows Google Chrome's Modern Web Guidance (`npx modern-web-guidance@latest search "<topic>"` / `retrieve <id>`), in particular `client-side-encryption`, `passkeys`, `passkey-registration` and `trusted-types`.
