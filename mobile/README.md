# Mobile

Mobile clients for Jarvis.

## Android

The native Android client lives in
[`android-wellbeing-app/`](./android-wellbeing-app/README.md) (package
`com.jarvis.wellbeing`) — a Kotlin + Jetpack Compose app that pairs with Jarvis,
syncs usage telemetry and Health Connect data, and surfaces the Assistant
conversation (Jarvis tab), Home (Today) and a device settings sheet (#577).

Start with that app's [`README.md`](./android-wellbeing-app/README.md) for the
source layout and the build/test commands.

## Pause during focus

While a focus block is running, opening a tracked app on the phone shows a pause
over it that asks "What pulled you here?" (#557). Outside focus nothing pauses.
The app needs Usage access and Display over other apps for it; see the app
README's *Pause during focus* section.

## Money capture

The Android app no longer captures money. Phone notification and SMS capture
(#331, #339) were removed in #351: Money reads Gmail instead (spec #350), so the
app has no notification-listener service, no SMS receiver or `READ_SMS` /
`RECEIVE_SMS` permission, and no Money capture card under **More**. The backend
review surface (`GET /api/finance/review`) and the shared evidence pipeline stay;
see `backend/app/domains/finance/README.md`.

Historical context (legacy, not the current app): [`android-automate-setup.md`](./android-automate-setup.md)
and [`flow-description.md`](./flow-description.md).
