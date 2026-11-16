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

## Money capture

The Android app no longer captures money. Phone notification and SMS capture
(#331, #339) were removed in #351: Money reads Gmail instead (spec #350), so the
app has no notification-listener service, no SMS receiver or `READ_SMS` /
`RECEIVE_SMS` permission, and no Money capture card under **More**. The backend
review surface (`GET /api/finance/review`) and the shared evidence pipeline stay;
see `backend/app/domains/finance/README.md`.

Historical context (legacy, not the current app): [`android-automate-setup.md`](./android-automate-setup.md)
and [`flow-description.md`](./flow-description.md).
