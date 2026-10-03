# The Conversation API accepts device tokens

**Superseded by ADR-0032** — the Android app signs in with the user's email and password instead, so the Conversation API needs no device-token extension.

`POST /api/conversation/turn` accepts a paired device token as well as a user JWT, so the Android app can reach the Conversation without a separate login. The app already pairs by device token, and a user-JWT login would add a second credential and friction to a single-user product with no multi-device requirement today; a user-JWT flow can be layered on later if web sign-in or multi-device appears. Considered: full user-JWT login on Android (truer multi-device auth, but new friction now), and keeping the surfaces auth-split (simplest now, but leaves mobile unable to reach the Conversation).
