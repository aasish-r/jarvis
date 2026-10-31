# Mobile

Mobile clients for Jarvis.

## Android

The native Android client lives in
[`android-wellbeing-app/`](./android-wellbeing-app/README.md) (package
`com.jarvis.wellbeing`) — a Kotlin + Jetpack Compose app that pairs with Jarvis,
syncs usage telemetry and Health Connect data, and surfaces the Assistant
conversation, Today, and settings.

Start with that app's [`README.md`](./android-wellbeing-app/README.md) for the
source layout and the build/test commands.

## Money capture (Android)

The phone can capture **payment notifications from an allowlist of bank/UPI
apps** and upload only the filtered text to Money's review queue (#331,
ADR-0055). Capture is an evidence source, not a ledger writer: the backend
re-parses each upload with the same deterministic rules as Gmail, auto-books only
trusted complete matches and stages everything else for review in the Money
workspace. The whole notification stream never leaves the phone.

Setup (owner, on the phone):

1. Pair the device (Settings → More → Connection) and open **More → Money
   capture**.
2. Tap **Allow notification access** and enable **Jarvis Assist** under
   *Settings → Notifications → Device & app notifications* (the exact path
   varies by OEM). The card shows the allowlist and the last upload.
3. Optional, personal builds only: toggle **Bank SMS (personal build only)** and
   allow the SMS runtime permission. Only allowlisted bank sender IDs are read;
   OTPs, payment requests, failures and promos are filtered on the device. Sender
   ids are matched by their stable six-char DLT header: the
   `<operator>-<header>-<type>` form (`AD-HDFCBK-S`, `JX-ICICIT-S`,
   `VA-DOPBNK-G`) is reduced to the header before the allowlist, so operator
   codes and T/S/P/G suffixes never decide whether an SMS is read. The allowlist
   lives in `FinanceCaptureConfig.BANK_SMS_SENDERS` and is mirrored by
   `parsers._BANK_SMS_SENDERS` on the server.
4. Captured items show up in `GET /api/finance/review` (and the Money review
   strip). Accepting or ignoring them is the human gate.

What is **not** covered:

- **No notification backfill.** Notifications posted before access was granted
  are never seen, and removing the grant stops capture until it is restored. The
  one-time SMS import below is the only history path; bank SMS already in the
  inbox can be imported, notifications cannot.
- **Best-effort, gap-prone.** A force-stopped app runs nothing until it is
  opened again; aggressive OEM battery savers can kill the listener. The card
  says so rather than pretending capture is complete.
- **SMS is not available in a Play build.** Google Play's SMS & Call Log policy
  requires default-handler status or the discretionary "SMS-based money
  management" exception, with a Permissions Declaration Form and the permission
  as a promoted core feature. Jarvis currently ships over Firebase App
  Distribution, so the personal build may include it. A Play build must remove
  `READ_SMS`/`RECEIVE_SMS` and the `FinanceSmsReceiver` from
  `mobile/android-wellbeing-app/src/main/AndroidManifest.xml` and build with
  `-Pjarvis.smsCapture=false` (which makes `FinanceCaptureConfig.SMS_CAPTURE_ENABLED`
  false and compiles the read path out).
- **No amount/merchant trust from the client.** The phone only filters; the
  server's parsers decide the facts, so a client bug or tampered upload cannot
  invent a booking.

### One-time import of past bank SMS (#339)

Live capture starts at zero because both capture paths are live-only: the
notification listener has no history and the SMS receiver only sees new
messages. **More → Money capture → Past bank messages → Import past bank SMS**
is an owner-confirmed, resumable import of the SMS inbox that already exists on
the phone: each run walks a newer-to-older page, and **Continue past bank SMS**
walks further back until the start of the window. Notifications are OS-level
events and **cannot be recovered**.

- **On-device scan, bounded.** The import reads only the SMS inbox
  (`content://sms/inbox`) newest-first for the **last 365 days**, scanning at most
  **1,500 messages** and importing at most **200 matched bank messages** per run.
  Each row is filtered by the same on-device rules as live SMS capture: an
  allowlisted bank sender id, a rupee amount, and a payment verb; OTPs, payment
  requests, failed/declined messages and non-bank senders are dropped before
  anything leaves the phone. Bodies are truncated to 1,000 characters.
- **Same confidence gate as live capture.** Every imported item uploads with
  `"stage_only": true` as an import marker (it does not weaken the gate); the
  backend books it when the parse is trusted and complete (amount + account/card
  identity) and it is not a likely duplicate, exactly as it would for a live SMS.
  Only lower-confidence imports (truncated alerts, no account identity, possible
  duplicates, unrecognised wording) wait in the Money review strip, where they
  keep an "Imported from your message history" note. Strong duplicates merge into
  the existing expense.
- **Chunked, so nothing is dropped.** The scan enqueues a small batch, flushes
  it through the existing uploader (20-item upload batches, flush every 40
  imported items) and repeats; the bounded 200-item queue never overflows.
- **Resumable.** The import stores the oldest message it has processed as an
  exclusive cutoff in device preferences, so **Continue past bank SMS** reads the
  next older stretch instead of rescanning the newest 200. The cutoff is cleared
  when Bank SMS capture is turned off or the device is unpaired; when the whole
  365-day window has been walked the summary says there is nothing older. The
  preference keys are namespaced with a filter version (`_v2`): bump that suffix
  whenever `BANK_SMS_SENDERS` or the sender normalisation changes, so rows a
  stricter run wrongly skipped are scanned again. Re-scans are safe — the queue
  dedupes by external id and server ingest is idempotent.
- **Idempotent.** Backfilled items keep the same content-derived `external_id`,
  and the queue dedupes the import by that id rather than by content (identical
  "Rs.500 debited" SMS on different dates are different payments). Re-reading a
  page (e.g. after clearing app data) cannot book twice: the server reports the
  duplicates, which the summary surfaces.
- **Consent gates unchanged.** The action is disabled until the device is paired,
  **Bank SMS capture** is opted in and the `READ_SMS` permission is granted; it
  never affects notification capture. The header shows the last import time and
  a quiet result summary (scanned / imported / already imported / retry).
- **Personal build only.** Like live SMS capture, this is unavailable in a Play
  build (Play's SMS & Call Log policy): a Play build omits `READ_SMS` and builds
  with `-Pjarvis.smsCapture=false`, and the section reports it is not in the
  build rather than offering a dead action.

### Demo a phone capture (debug build)

The debug manifest exposes a gated injector that pushes a synthetic allowlisted
payment through the same filter → queue → upload path a real notification takes
(`src/debug/AndroidManifest.xml`, `FinanceCaptureDemoReceiver`; it is absent from
release builds and returns early unless `BuildConfig.DEBUG`):

```bash
adb shell am broadcast -a com.jarvis.wellbeing.DEBUG_CAPTURE \
  --es package com.google.android.apps.nbu.paisa.user \
  --es title "Payment successful" \
  --es text "You paid ₹250.00 to Swiggy"
```

Then open Money: the staged row appears in the review strip with the phone
evidence and a suggested Head. Accept or correct it there, or revoke access in
*Settings → Notifications → Device & app notifications* and confirm the More card
shows **Off**. Real devices still need a real bank/UPI notification for a true
listener test (notification capture cannot be replayed from history).

Historical context (legacy, not the current app): [`android-automate-setup.md`](./android-automate-setup.md)
and [`flow-description.md`](./flow-description.md).
