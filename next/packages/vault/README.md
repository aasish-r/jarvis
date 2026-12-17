# vault: keeping weeks safe, and opening them on a second device

No account, no email, no password. The device makes a code, and the code opens everything. Our server holds locked records it can't read, and it can't reset a lost code. Lose the code and every device that has it, and the weeks are gone. The screen must say that plainly.

| File            | What it does                                                                |
| --------------- | --------------------------------------------------------------------------- |
| `src/code.ts`   | Makes the code, reads it back when typed, puts it in a link                 |
| `src/keys.ts`   | Turns the code into the vault id and keys; signs and checks requests        |
| `src/seal.ts`   | Locks and opens one record                                                  |
| `src/client.ts` | `createKeep`, `peekKeep`, `openKeep`, `resumeKeep`, `sync`, `forget`        |
| `src/server.ts` | The server's rules, run by the Durable Object in `apps/web/worker/vault.ts` |
| `src/limits.ts` | Keeps per invite, run by `worker/limits.ts`                                 |
| `src/shape.ts`  | `itemOf`, `itemsOf`: the shape check every item from a keep passes          |
| `src/qr.ts`     | A small QR encoder for the link                                             |

## The code

160 random bits from the device's own randomness, written as nine groups of four in Crockford's alphabet: `7K3M-QX9P-…`. The alphabet has no I, L, O or U, and typing `o`, `i` or `l` reads as `0`, `1` or `1`. Case, spaces and dashes don't matter.

The last group is a checksum: Bech32's BCH code, cut to four characters. **Every single wrong character, every swap of two neighbours and every pair of wrong characters is caught on the device, before any request.** The test tries all of them. (The checksum is linear, so whether an error slips through doesn't depend on the code, and one code covers them all.)

The link is `https://<our address>/#keep=<code>`. The code sits after `#`, which browsers never send to any server, so it doesn't appear in our request logs (we keep none anyway), in `Referer` headers or in a proxy's logs. **The app must remove the fragment from the address bar as soon as it has read it** (`history.replaceState`), so it doesn't stay in the browser's history or get shared by accident.

The QR code holds the same link. `qr(link)` returns a matrix of booleans (byte mode, level M, versions 1 to 10, so up to 213 bytes). `qrPath(matrix)` gives an SVG path with the quiet zone included. It is tested module for module against matrices from an independent encoder (Python's `qrcode`), and by a decoder written separately in the test, which reads every length back.

## What comes from the code

All by HKDF-SHA-256 from the code's 20 bytes, salt `jarvis-keep-v1`, a different label for each:

| Label       | Becomes                                          | Lives                                                                 |
| ----------- | ------------------------------------------------ | --------------------------------------------------------------------- |
| `proof`     | An Ed25519 key pair that signs every request     | Private half: on the device, not extractable. Public half: the server |
| `account`   | AES-256-GCM key that wraps each record's own key | On the device only, not extractable                                   |
| `record-id` | HMAC key that turns an item id into a record id  | On the device only, not extractable                                   |

The **vault id** is the first 16 bytes of SHA-256 over the public key (22 characters). The task suggested a separate HKDF label for it; tying it to the public key is stronger. The server can check that the key offered at creation hashes to the vault id, so nobody can take a vault id they didn't derive. There is no "first write wins" race to lose.

**Why a signature and not an HMAC.** With an HMAC the server has to keep the HMAC key to check requests, so anyone with a copy of the table could make requests: read every record, overwrite them, or delete the vault. With Ed25519 the server keeps only the public key. A copy of every table lets nobody sign a request. Ed25519 is native WebCrypto in current Chrome, Safari, Firefox, Node and Workers.

**Record ids** are an HMAC of the item id. They look random to the server and can't be linked to the item, a calendar id or a mail ref, but every device holding the code gets the same record id for the same item. That's why two devices bringing in the same booking don't make two records.

## A locked record

Each record gets its own random 256-bit key. The item is put into JSON with its edit time, padded to 512, 2,048, 8,192 or 15,360 bytes, and encrypted with that key (AES-256-GCM). The record key is wrapped by the account key. The vault id, the record id and the write number are bound in as additional data, so a body moved to another record, another vault or another write fails to open.

```
1 byte format | 4 bytes write number | 12 wrap IV | 48 wrapped key | 12 IV | ciphertext + tag
```

The server sees only `id`, `seq`, `gone` and `body`. `gone` is a hint for the server, and devices trust only what the body says. The test plants a name, a place, an amount, dates, a mail ref and item ids, then searches every table, every request URL, header and body, and (in the `wrangler dev` run) the Durable Object's SQLite files on disk. None of them appear, and nor does the code.

What size still says: which of four steps a record falls into, how many records there are, and how often each changes.

## The server

One Durable Object with its own SQLite per vault id. Three tables:

| Table     | Holds                                                    |
| --------- | -------------------------------------------------------- |
| `meta`    | vault id, public key, last seq, the day it was last used |
| `records` | `id`, `seq`, `gone`, `body`                              |
| `seen`    | the nonces of the last ten minutes, to refuse replays    |
| `gone`    | after a delete, only its time, for ten minutes           |

Every request, reads included, carries `authorization: Keep <ms>.<nonce>.<signature>`. The signature covers the method, the path with its query, the time, a random nonce and the body's SHA-256. The server refuses:

- a signature that doesn't check out, a vault that doesn't exist, a malformed path and a nonce it has seen. All four get the same answer, `404 {"error":"unknown"}`. A missing vault checks against a fixed stand-in key, so it takes the same work as a real one. A guessed id writes nothing at all.
- a time more than five minutes off: `401 {"error":"clock","now":…}`, but only once the signature is good. The device corrects its offset and tries again.
- creating a vault without a valid invite from `INVITE_CODES` (comma separated). The check compares SHA-256 hashes, so it takes the same time whatever was typed. Answer: `403 {"error":"invite"}`. Opening an existing vault needs no invite. An invite shorter than 16 characters is refused unless the request is to localhost (so `INVITE_CODES:test` works in `wrangler dev` and nowhere else).
- guessing invites: only by length. Invites must be 16 characters or more (made at random: `openssl rand -base64 18`). Wrong invites are not counted per address: a right invite is never refused, so a guesser would see the right one work even from a "blocked" address, and a count could only lock out the other people behind that address.
- too many keeps from one invite: 10 a day (`429 {"error":"today"}`, the device says "This invite has made all the keeps it can today" and doesn't ask again) and 100 ever (`403`). Counted in the `Limits` object named by a digest of the invite, as numbers only. Everyone holding an invite shares its count.
- bringing a deleted vault back: a delete drops the records and the key at once and leaves a tombstone for ten minutes (the delete's time and the nonces already seen), so neither the delete nor the create can be played again. Then the tombstone goes too.

| Route                                                           | Does                                                                                                                               |
| --------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `PUT /api/vault/:id` `{key, invite?}`                           | Creates the vault, or confirms it exists                                                                                           |
| `GET /api/vault/:id/records?since=n`                            | Records after seq `n`, up to 500 or 1 MB a page                                                                                    |
| `POST /api/vault/:id/records` `{records:[{id,gone,body,base}]}` | Writes up to 100. Each says which seq it replaces (`base`); one that is out of date is refused as a conflict and the device merges |
| `DELETE /api/vault/:id`                                         | Forgets the records and the key; a ten-minute tombstone (time and nonces only) refuses replays, then goes                          |

Limits: 2,000 records, 16 KB a record, 4 MB in all, 2 MB a request, 120 requests a minute per vault. A full vault refuses the whole write, and the changes stay on the device.

**Unused vaults are deleted after 12 months.** Each use moves an alarm to a year ahead, at most once a day. When it fires with no use in between, the vault is deleted. The screen that shows the code should say this.

Nothing is logged: no `console` calls, errors return a fixed word, and `wrangler.jsonc` turns observability off.

## Opening a keep from a link

A keep link can come from anyone, so opening one never quietly makes it this person's weeks:

- Every item opened from a keep, by `sync` or `peekKeep`, passes `itemOf` first: the fields an item has and nothing else, each of the right type (real days, a rule with exactly one of `days`, `at`, `n`, a known basis). Anyone holding the code can lock anything, so an item of the wrong shape is left out (warning `unreadable`), and one bad record costs that item, never the page. `itemOf` is exported for the app's "Open a copy". If `days` gives items a new field, `src/shape.ts` stops typechecking until the check knows it.
- `peekKeep(code, { fetch })` reads what a keep holds without joining it: `{ ok: true, items, changedAt }` or `{ ok: false, failure }`. It stores nothing on the device and sends only signed reads, so the screen can show whose weeks these are first.
- `openKeep(code, opts)` refuses (`replace`) when this device already has a different keep, before sending anything, unless called with `replace: true`. The old code is gone from this device after that, so the screen should have the person save it first.
- Nothing on the device joins the keep unless it is passed as `bring: Item[]`. Without it, the first `sync` sends nothing from this device, whatever list it is given, and returns the keep's items. Whoever holds the code sees what is brought, so the screen should say so.

## Sync

`sync(items)` takes every item the device has and returns the list to use from then on. It never throws for a bad network.

1. It compares each item with what it last agreed with the server and stamps changes with an edit time. That time comes from a clock that never runs backwards and jumps past any time seen from another device, so an edit made after seeing someone else's always wins, even on a phone whose clock is behind.
2. It pulls records after the last seq it read, and opens each one. For each item, the later edit time wins (ties go to a fixed order, so every device agrees). The whole item wins, not single fields.
3. It pushes what changed, each write naming the seq it replaces. If another device got there first, it pulls and merges again, up to three rounds.
4. Every step is saved to the store as it goes. A change stays marked until the server has confirmed it. A write whose answer was lost is recognised when it comes back in the next pull.

**Using it from the app.** Pass the list the last `sync` returned, plus the person's edits since. A call made before an earlier call returned (two quick calls with the same list) is safe: what the earlier result brought is handed over again, not read as deleted. After a reload, tell `resumeKeep(opts, builtOn)` which keep the saved list came from (save the code beside the list). If it wasn't this one, the keep is joined afresh: its own list comes down and nothing of the old list goes up. That covers a page closed between storing the keep and storing the list, and a second tab.

**Opening is one step.** `openKeep` stores nothing. The device follows the new keep only when the first `sync` has its list (`status().joining` turns false); closed or offline before that, the device is as it was, its own keep included. A replaced keep whose sync ends late can't write to the store again, and says `elsewhere`.

The test runs two devices through 40 random edits and deletes on a network that drops 35% of requests before the server and 25% of answers after it, across seven seeds. Every edit shows on its own device straight away, and both devices end with exactly the newest version of every item.

## What a server that misbehaves can and can't do

| It tries to                                                  | What happens                                                                                                                         |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| Read a record                                                | It can't: no key on the server opens one                                                                                             |
| Change a body                                                | Fails to open; ignored; warning `changed-on-server`                                                                                  |
| Swap bodies between records, or bring one from another vault | Fails to open, because the ids are bound in; same warning                                                                            |
| Hand back an older copy of a record this device has seen     | Noticed by the write number; warning `older-copy`; the newer copy is written back                                                    |
| Wind the whole vault back                                    | Noticed when its seq drops below what this device read; warning `older-copy`; everything is read again and newer writes are put back |
| Forge or replay a request                                    | Refused; it holds only the public key, and nonces are remembered                                                                     |

**What can't be detected:**

- **A device that has never seen the newer state.** A second device opened today can't tell it was handed an older but consistent copy.
- **Withholding.** The server can leave out records, or stop showing one device's writes to another. Each device stays consistent with itself, so neither can tell. Spotting this needs a signed list of every record, which doesn't fit in one 16 KB record at 2,000 items.
- **Delete.** Anyone holding the code can delete the vault. The server operator can delete it too, or refuse to serve it.
- **Metadata.** The server sees when a device syncs, from which address, how many records change, and how often.

## Warnings and failures

`keep.status()` returns `{ synced, waiting, offline, warning }`. `WARNING_TEXT` and `FAILURE_TEXT` hold the plain words. `changed-on-server` and `older-copy` stay until `keep.clearWarning()`, so the person sees them. The others clear on the next good sync.

`createKeep`, `openKeep` and `forget` throw a `KeepError` with a `kind`: `code`, `invite`, `unknown`, `offline`, `clock`, `busy`, `today`, `server` or `replace`. `peekKeep` returns the same kinds instead of throwing. Never show its message: use `FAILURE_TEXT[kind]`.

## Known limits

- The code is kept in the store (`localStorage` in the app) so the device can sync without asking again. Anything that can run script on our page can read it, so the strict content security policy in `worker/headers.ts` matters here. Keeping non-extractable `CryptoKey`s in IndexedDB instead would hide the code from such a script after the first open. Passkeys are planned for when the final address is chosen.
- One code opens the vault. There's no way yet to remove one device, or to change the code without making a new vault and moving everything across.
- A tombstone (a deleted item) stays as a record forever and counts towards the 2,000.
- Nothing slows a guesser but the length of invites. A short or guessable invite in `INVITE_CODES` is the weak point; the 16-character minimum can't tell "meera-and-ravi-01" from a random one.
- Looking inside a keep (`peekKeep`) counts as using it, so it moves the year-long deletion date like any sync.
